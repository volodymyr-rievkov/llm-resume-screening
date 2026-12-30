# SPEC: Resume screening prototype, part `llm`

LLM client, schemas and prompts (section 7). Read [`SPEC.md`](SPEC.md) first: it holds the scope and the index of parts; section numbers are global.

## 7. LLM

### 7.1 Client (`llm/client.py`, `llm/openai_client.py`, `llm/retry.py`)

```python
@dataclass(frozen=True, slots=True)
class LlmRequest:
    system: str
    user: str
    schema_name: str
    schema: Mapping[str, Any]

class LlmError(Exception)
class LlmRateLimitError(LlmError):            # attribute retry_after_seconds: float | None; message below
class LlmProviderError(LlmError)              # any other provider failure; message is human-readable
class LlmTransientError(LlmProviderError)     # 5xx or connection failure (not a timeout); retried (below)

RATE_LIMIT_MESSAGE = "Rate limit reached. Try again in {seconds} s."
RATE_LIMIT_LATER_MESSAGE = "Rate limit reached. Try again later."

class LlmProviderClient(Protocol):
    @property
    def model(self) -> str: ...
    async def complete_json(self, request: LlmRequest) -> str: ...   # raw JSON text
```
`LlmRateLimitError(retry_after_seconds: float | None = None)` builds its own message, shown to the user as is:
`RATE_LIMIT_MESSAGE.format(seconds=max(1, math.ceil(retry_after_seconds)))` when a hint is given (e.g. `7.2` →
`"Rate limit reached. Try again in 8 s."`, `0` → `"… in 1 s."`), else `RATE_LIMIT_LATER_MESSAGE`. The provider's own
error text is never shown (it may hold account ids). The two constants live in `llm/client.py`.

`OpenAiCompatibleClient(profile: LlmProfile, http_client: httpx2.AsyncClient | None = None)` builds
`AsyncOpenAI(base_url=…, api_key=…, timeout=…, max_retries=0, http_client=http_client)` from the profile and calls
`chat.completions.create(model=…, messages=[{"role": "system", …}, {"role": "user", …}],
response_format={"type": "json_schema", "json_schema": {"name": schema_name, "strict": True, "schema": schema}},
reasoning_effort=…, max_completion_tokens=profile.max_output_tokens)`. `model` returns `profile.model`.
Result handling, in this order:
1. SDK errors, checked in this order (the SDK's `APITimeoutError` subclasses `APIConnectionError`). The provider's
   error text (`str(error)`) is never put in a message: it may hold a masked key or account ids. Each message is a
   fixed constant in `llm/openai_client.py`, `{status}` being `error.status_code`; the SDK error stays as
   `__cause__` (`raise … from error`):

   | SDK error | Raised | Message constant = text |
   |---|---|---|
   | `RateLimitError` | `LlmRateLimitError(retry_after_seconds)` | own message (above) |
   | `APITimeoutError` | `LlmProviderError` | `PROVIDER_TIMEOUT_MESSAGE = "The AI provider did not respond in time."` |
   | `APIConnectionError` | `LlmTransientError` | `PROVIDER_UNREACHABLE_MESSAGE = "Could not reach the AI provider."` |
   | `InternalServerError` (any 5xx) | `LlmTransientError` | `PROVIDER_UNAVAILABLE_MESSAGE = "The AI provider is unavailable (HTTP {status})."` |
   | `AuthenticationError` (401), `PermissionDeniedError` (403) | `LlmProviderError` | `PROVIDER_AUTH_MESSAGE = "The AI provider rejected the API key (HTTP {status})."` |
   | other `APIStatusError` (other 4xx) | `LlmProviderError` | `PROVIDER_REJECTED_MESSAGE = "The AI provider rejected the request (HTTP {status})."` |
   | `APIResponseValidationError` | `LlmProviderError` | `PROVIDER_INVALID_RESPONSE_MESSAGE = "The AI provider sent an invalid response."` |
   | any other `APIError` | `LlmProviderError` | `PROVIDER_FAILED_MESSAGE = "The AI provider request failed."` |

   `retry_after_seconds` comes from the `retry-after` response header parsed as float; missing, not a number, not
   finite (`inf`, `nan`, or an overflow such as `1e400`) or negative → None (so 7.1's retry uses W). `0` is kept.
2. No `choices` → `LlmProviderError("empty response")`.
3. `choices[0].finish_reason == "length"` → `LlmProviderError("response was cut by the output token limit")`; any
   other value except `"stop"` → `LlmProviderError(f"response did not finish normally: {finish_reason}")`. A
   finish reason is never ignored: a cut response would only fail validation and waste the retries.
4. Empty or missing content → `LlmProviderError("empty response")`; otherwise return the content.

```python
type Sleep = Callable[[float], Awaitable[None]]   # defined once, in llm/retry.py

async def call_with_retries(client: LlmProviderClient, request: LlmRequest, profile: LlmProfile,
                            sleep: Sleep = asyncio.sleep) -> str
```
Calls `client.complete_json(request)`; on an error, decides by this table (`W` = `profile.retry_wait_seconds`):

| Error | Action |
|---|---|
| `LlmRateLimitError`, `retry_after_seconds` > W | re-raise at once, no wait (the user sees the wait in the message) |
| `LlmRateLimitError`, `retry_after_seconds` ≤ W (0 included) | retry after `retry_after_seconds` |
| `LlmRateLimitError`, `retry_after_seconds` None | retry after W |
| `LlmTransientError` | retry after W |
| any other error (`LlmProviderError`, including timeouts) | propagate at once |

A retry happens only while fewer than `profile.max_retries` retries were made for this call; otherwise the error of
the last attempt is re-raised. 429s and transient errors share that budget, so one call sends at most
`1 + max_retries` requests. Fixed waits: no exponential backoff (with so few retries it changes nothing) and no jitter
(at most `EVALUATION_LLM_MAX_CONCURRENCY` workers in one process). The SDK's own retries stay off (`max_retries=0`):
they cannot fail fast on a long `Retry-After`.

Retries do not count as validation attempts. Every caller passes `sleep` through so unit tests never sleep. Each service
uses its own profile and client: extraction `settings.extraction_llm`, evaluation `settings.evaluation_llm`; `attempts = 1 + profile.validation_retries`.

### 7.2 Schemas (`llm/schemas.py`)

Strict-mode rules: every property required, `additionalProperties: false`, nullable via a type list. **No
`maxLength`** in schemas (provider support is unclear); lengths are stated in prompts and enforced in code.

**Property order is part of the contract**: in strict mode the model writes properties in schema order, so each item
puts the evidence (`quote`) first, then the text derived from it, and in ratings the `rating` last, after the
`explanation` that justifies it. Both `required` and `properties` follow that order.

| Builder | Schema name | Response model | Shape |
|---|---|---|---|
| `requirements_schema()` | `requirements` | `ExtractionResponse` | one array per category, in `Category` order, keys are the `Category` values; item: `quote`, `text` |
| `repair_schema(requirement_ids)` | `requirement_fixes` | `RepairResponse` | `fixes`: array of `requirement_id`, `quote`, `text` |
| `ratings_schema(requirement_ids)` | `ratings` | `RatingsResponse` | `ratings`: array of `requirement_id`, `quote` (nullable), `explanation`, `rating` (0, 1, 2) |

`requirement_id` is an enum of the given ids. No `maxItems` on the category arrays (provider support unverified); the limits are stated in the prompt and the
caller (8.2) still applies them.

The pydantic response models (`extra="forbid"`) parse the JSON; their field order mirrors the schemas. "Structurally
invalid" = `json.JSONDecodeError` or `pydantic.ValidationError` when parsing them. The schema names
(`LlmRequest.schema_name`) are constants next to the service that sends them.

### 7.3 Prompts (`llm/prompts.py`)

The texts live only in the module; this section holds what they rely on. `{…}` in them are `str.format` fields filled
from the rules (4.2): the base limits, never `allowed(...)`, and `CATEGORY_LIMITS`. Every JSON embedded in a user
message is compact, one line, with `ensure_ascii=False`. **A change of a prompt text is checked on real calls**, as in 7.4.

Prompts own every text sent to the LLM; services pass problem kinds (`ExtractionProblem`, `EvaluationProblem`), not texts.

| Builder | Message |
|---|---|
| `build_extraction_system()` | `EXTRACTION_SYSTEM`; also the system message of a repair |
| `build_extraction_user(vacancy_text)` | the vacancy in `<vacancy>` tags |
| `build_repair_user(items, vacancy_text)` | the invalid items (`RepairPromptItem`: id, category, text, quote, problems as reason texts), then the vacancy |
| `build_evaluation_system()` | `EVALUATION_SYSTEM` |
| `build_evaluation_user(requirements, resume_text, problems=None)` | with `problems`: a line that names the invalid requirements and why; then the requirements as id and text (no category: the model does not need it), then the resume in `<resume>` tags |

`requirements` are `(llm_id, Requirement)` pairs in send order. Reasons are rendered in the enum declaration order,
whatever order the caller gives them in. `problems` keys are `llm_id`s, rendered in the order of `requirements`;
keys that are not in `requirements` are skipped, and an empty `problems` mapping is treated as `None`.

Delimiters: before `vacancy_text` or `resume_text` is wrapped in its tags (all three user builders), every
opening or closing `vacancy` or `resume` tag in it is removed, so the text cannot close its own block and add
instructions after it. A tag is `_DELIMITER_TAG = re.compile(r"<\s*/?\s*(?:resume|vacancy)\b[^<>\n]*>?",
re.IGNORECASE)` (both names in both texts; any case; spaces and attributes allowed; an unclosed tag up to the end
of its line). Removal (`_without_delimiters(text: str) -> str`, private) repeats `sub("", …)` until the text stops
changing, so a tag split by another (`<res<resume>ume>`) is removed too. Other `<…>` (`<5 years`, `List<String>`,
`<resumes>`) are kept. Only the prompt changes: stored texts, the resume text preview (10) and the quote checks
(5.3) still use the original text, so a quote that spans a removed tag is not confirmed. General prompt injection
inside the block is answered only by the system prompts' "data, not instructions" line.

Rules of the texts that are there for a reason (evidence in 7.4):

- `EXTRACTION_SYSTEM`: the category limits are called "maximums, not targets"; `critical` needs an explicit mark in the
  vacancy, an item only listed under a requirements heading is `must_have`; a full category never pushes items into
  another one.
- `EVALUATION_SYSTEM`: only what the resume states counts; rating 1 is defined by examples, among them a requirement that
  names several things and is met in part.
- Both: quotes are the shortest exact substring in the original language, everything else is in English.

Requirement ids of a repair are `R<n>` with the 1-based index of the item in the flattened first extraction response (8.1
step 1). In an evaluation, requirement ids sent to the LLM are `R<n>` where n is the 1-based index in the evaluated list (included
requirements ordered by category CRITICAL, MUST_HAVE, NICE_TO_HAVE, then `position`).

### 7.4 Real-call measurements

Groq free tier, `openai/gpt-oss-120b`, Djinni sample data. The limits then (response headers): 8,000 tokens/minute and
100 requests/day.

**Prompt texts** (2026-12-22, 20 calls, effort `low`, 2 vacancies with 3 resumes each):
- Without "maximums, not targets" the category limits were read as targets: 12 items instead of 6, padded with duties and
  an invented requirement. Without the "marks it as mandatory" rule, plain items under a requirements heading became
  critical. The current text gave 6–7 items per vacancy, none invented.
- Every quote miss of the extraction was a U+2011 hyphen in place of `-` (hence the dash rule in 5.3).
- The current evaluation text follows the definition of rating 1 (a two-part requirement with one part shown gets 1, not
  2) and avoids generous inferences.

**Defaults of 3.1** (2026-12-30, one vacancy with 8 requirements; extraction with `medium`; 10 resumes with `low`, one at a
time, among them a composed largest case of 10,000 chars and 20 requirements):
- **Result**: all 10 evaluated in 113 s; 15 successful requests (5 of them follow-ups) and 10 429s; every quote confirmed.
- **Concurrency 1**: tokens per minute are the bottleneck, not the request count; the batch used about 24k tokens. Two
  parallel requests (measured with `medium`) only compete for the same tokens: 6 of 12 got a 429.
- **Retry wait**: evaluation 429s asked for 1–25 s, the longest for the largest case. Hence 30 s in the background
  evaluation. Extraction keeps 5 s, because the recruiter waits for it on the screen.
- **Timeout 15 s, output 4,096 tokens**: slowest call 3.0 s, longest output 2,014 tokens (both `medium`); the largest case
  took 1.8 s and 1,238 tokens.
- **Effort**: `medium` for extraction, one call that every rating depends on; `low` for evaluation. The same 10 resumes
  with `medium`: 193 s and 34k tokens, against 113 s and 24k. Checked by hand (92 ratings, one reviewer), 7 ratings were
  off with `low` and 8 with `medium`, all by one step: no visible gain for the extra tokens.
