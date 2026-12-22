# SPEC: Resume screening prototype, part `backend`

Services, storage and HTTP API (sections 8–10). Read [`SPEC.md`](SPEC.md) first: it holds the scope and the index of parts; section numbers are global.

## 8. Services

### 8.1 Requirement extraction (`services/requirements_extractor.py`)

```python
class ExtractedRequirement(BaseModel, frozen): category: Category; text: str; quote: str | None; quote_confirmed: bool
class ExtractionFailedError(Exception)   # no structurally valid extraction within the attempts

async def extract_requirements(client, vacancy_text: str, settings: Settings, sleep=asyncio.sleep) -> list[ExtractedRequirement]
```
Uses `settings.extraction_llm` (7.1). `attempts = 1 + validation_retries`, shared by the extraction request and
repair requests. `LlmError` propagates.
1. **Extraction:** send the extraction request until a structurally valid response arrives, each try consuming an
   attempt. None within the attempts → `ExtractionFailedError`. Zero items is a valid result (no minimum). The
   response is **flattened** into one list: the `critical` items, then `must_have`, then `nice_to_have`, each array
   in its own order, every item getting the category of its array; ids `R1…Rn` follow this list.
2. **Classify** each item (text and quote are stripped first; an item may have several problems):
   `text_invalid` (text empty or `len > allowed(MAX_REQUIREMENT_CHARS)`), `quote_too_long`
   (`len > allowed(MAX_QUOTE_CHARS)`),
   `quote_not_found` (not `quote_exists(quote, vacancy_text)`; checked only when the quote is not too long).
3. **Repair:** while attempts remain and some items have problems, send one repair request (7.3) for those items
   only. A structurally invalid repair response consumes the attempt and changes nothing. Otherwise, for each item
   in the request, the **first** fix with its id replaces the item's text and quote (category unchanged) and the item
   is classified again; items without a fix keep their problems. Duplicate and unknown ids are ignored.
4. **After the attempts:** items whose text is empty are dropped. Every other item is kept as is, never cut:
   `quote_confirmed = False` if a quote problem remains, else True. A quote that is empty after stripping (e.g. `" "`)
   is returned as `None` (still `quote_confirmed=False`). A text over `allowed(MAX_REQUIREMENT_CHARS)` stays and is
   flagged by the API (`text_too_long`, 10) as a warning; it does not block approval (8.2).
5. Returns items in the flattened order. The caller (8.2) applies category limits (the model may still exceed them).

### 8.2 Requirements service (`services/requirements_service.py`)

```python
async def run_extraction(repo, client, session: Session, settings, sleep=asyncio.sleep) -> list[Requirement]   # client = extraction client
async def add_requirement(repo, session, category: Category, text: str, settings) -> Requirement
async def update_requirement(repo, session, requirement_id: int, *, text: str | None, category: Category | None, included: bool | None, settings) -> Requirement
async def delete_requirement(repo, session, requirement_id: int) -> None
async def approve_requirements(repo, session, settings) -> None
```
- `run_extraction`: requires a vacancy (`no_vacancy`) and not-approved requirements (`requirements_locked`). Deletes all
  existing requirements of the session, calls 8.1, stores items in returned order with `source=LLM`. Per category,
  the first `CATEGORY_LIMITS[c]` items get `included=True`, the rest `included=False`.
- `add_requirement`: text stripped, 1..`allowed(MAX_REQUIREMENT_CHARS)` chars (else 422 `invalid_requirement`); category
  must have room (`category_full`); stored with `source=MANUAL`, `quote=None`, `quote_confirmed=None`,
  `included=True`.
- `update_requirement`: same text rule for a new text; the resulting (category, included) must fit the limit,
  counting the other included requirements (`category_full`). `source`, `quote` and `quote_confirmed` never change.
- All mutations, extraction and approval require `requirements_approved == False` (`requirements_locked`).
  **Approval is final** for the session; changing requirements afterwards needs a new vacancy (deferred item 6).
- `approve_requirements`: needs ≥1 included requirement (`no_included_requirements`); sets approved. A text over
  `allowed(MAX_REQUIREMENT_CHARS)` (only possible from extraction) does not block approval; the UI shows a warning.

### 8.3 Resumes service (`services/resumes_service.py`)

```python
class AddResumeResult(BaseModel, frozen): resume: Resume; duplicate: bool
async def add_resume(repo, session, filename: str, text: str, settings) -> AddResumeResult
async def delete_resume(repo, session, resume_id: int) -> None
async def retry_resume(repo, session, resume_id: int) -> Resume
```
- `add_resume`: requires a vacancy (`no_vacancy`). `clean_text`, then the checks in section 6 in this order:
  too short, too long, duplicate (returns the existing resume with `duplicate=True`), count limit. Stores the
  cleaned `text`, its sha256 hash, status PENDING.
- `delete_resume`: 409 `resume_processing` when PROCESSING; deletes the resume and its ratings.
- `retry_resume`: only from FAILED (else 409 `invalid_state`); sets PENDING, clears `error`. The route then starts
  the runner.

### 8.4 Resume evaluation (`services/resume_evaluator.py`)

```python
class EvaluationFailedError(Exception)    # message is shown to the recruiter
async def evaluate_resume(client, requirements: Sequence[Requirement], resume_text: str, settings, sleep=asyncio.sleep) -> list[RatingDraft]
```
`RatingDraft` is defined in 4.1; `repo.save_ratings` attaches the `resume_id`.

Uses `settings.evaluation_llm` (7.1). Algorithm (`attempts = 1 + validation_retries`, shared by full and partial
requests):
1. `pending` = all requirement ids; `accepted` = {}; `last_item` = {} (last item seen per id); `problems` = None.
2. While attempts remain and `pending` is not empty: send a request for `pending` only (schema enum = their `R<n>`
   ids, user message with `problems`). Structurally invalid → consume the attempt, keep `pending` and `problems`,
   continue. Otherwise, for each id in `pending`, take the **first** item with that id (later duplicates and unknown
   ids are ignored), store it in `last_item`, and collect every problem that applies (explanation and quote are
   stripped first):
   - no item → `missing` (no other checks)
   - explanation empty or `len > allowed(MAX_EXPLANATION_CHARS)` → `explanation_invalid`
   - rating 1/2 and quote None or empty → `quote_missing`
   - rating 1/2 and `len(quote) > allowed(MAX_QUOTE_CHARS)` → `quote_too_long`
   - rating 1/2, quote not too long, and not `quote_exists(quote, resume_text)` → `quote_not_found`
   - no problems → accepted (rating 0: quote set to None).
   Ids that are not accepted form the next `pending` and `problems`. `last_item` is never cleared: an id missing
   from a later response keeps the item from an earlier one.
3. After the loop (attempts used up, whatever the last response was), for each still-pending id: if it has no
   `last_item` (never rated), or its `last_item` explanation is empty → raise `EvaluationFailedError("The model did
   not return a valid rating and explanation for every requirement after retries.")`. No ratings of the resume are
   saved.
4. Otherwise accept its `last_item` as is (nothing is ever cut): an explanation over
   `allowed(MAX_EXPLANATION_CHARS)` is kept; `evidence_confirmed=False` if the `last_item` has a quote problem
   (`quote_missing`, `quote_too_long`, `quote_not_found`), else True; the quote as returned, None if empty after
   stripping.
5. Items accepted in step 2 get `evidence_confirmed=True`; rating 0 is always True with quote None.

`LlmRateLimitError` (after 7.1 retries) → `EvaluationRateLimitedError(str(error))`, i.e. the 7.1 rate-limit message
with the wait; `LlmProviderError` → `EvaluationFailedError(f"Provider error: {message}")`.
```python
class EvaluationRateLimitedError(EvaluationFailedError)   # lets the runner (8.5) stop the batch
```

### 8.5 Evaluation runner (`services/evaluation_runner.py`)

```python
class EvaluationRunner:
    def __init__(self, repo, client: LlmProviderClient, settings: Settings, sleep=asyncio.sleep) -> None  # evaluation client
    def start(self, session_id: str) -> None        # no-op if already running for the session
    def is_running(self, session_id: str) -> bool
    async def cancel(self, session_id: str) -> None # cancels and awaits the task
    async def wait(self, session_id: str) -> None   # test helper: awaits the task if any
```
- `start` creates one `asyncio.Task` per session (kept in a dict, removed on completion). The task runs
  `EVALUATION_LLM_MAX_CONCURRENCY` workers in an `asyncio.TaskGroup`. Each worker loops: `repo.claim_next_pending(session_id)`
  (atomically sets the lowest-position PENDING resume to PROCESSING and returns it, or None → worker ends);
  `evaluate_resume` with the session's included requirements; on success `repo.save_ratings` + status DONE +
  `model=client.model`; on `EvaluationFailedError` status FAILED + `error=str(exc)`.
- **A rate limit stops the batch.** On `EvaluationRateLimitedError` the resume is set FAILED as above (its error says
  when to try again), and the task stops claiming: every worker ends after its current resume, the rest stay
  PENDING, and the task ends. Without this rule each worker would claim the next resume, hit the same limit at once,
  and mark every remaining resume FAILED. The user starts evaluation again after the wait; it continues with the
  PENDING resumes. Other failures affect only their own resume.
- Resumes set to PENDING while the task runs (retry, new upload) are picked up by running workers.
- On cancel, a resume left in PROCESSING is set back to PENDING.
- App startup: `repo.reset_processing()` sets every PROCESSING resume to PENDING.
- Evaluation start requires approved requirements (`requirements_not_approved`).

### 8.6 Results (`services/results_service.py`)

```python
class RatingView(BaseModel, frozen): requirement_id: int; category: Category; requirement_text: str; rating: int; explanation: str; quote: str | None; evidence_confirmed: bool
class CandidateResult(BaseModel, frozen): resume_id: int; filename: str; rank: int; group: Group; score: float; counts: dict[Category, CategoryCount]; unconfirmed_count: int; ratings: list[RatingView]
class PendingCandidate(BaseModel, frozen): resume_id: int; filename: str; status: ResumeStatus; error: str | None
class Results(BaseModel, frozen): model: str; evaluated: list[CandidateResult]; not_evaluated: list[PendingCandidate]

async def build_results(repo, session, model: str) -> Results
```
- `evaluated`: DONE resumes. Score, group and counts are computed at read time from the stored ratings and the
  current included requirements (4.3). Sorted by `ranking_key`; `rank` is 1-based. `score` rounded to 1 decimal
  **after** sorting. `ratings` ordered like the LLM ids (7.3).
- `not_evaluated`: every other resume by `position`.

### 8.7 CSV export (`services/csv_export.py`)

`def results_to_csv(results: Results) -> str`. `csv` module, `\r\n` line ends; the route encodes `utf-8-sig`.
Header: `rank,resume,status,group,score,category,requirement,rating,explanation,quote,evidence_confirmed,model,error`.
One row per (evaluated candidate, rating), in rank then rating order; one row per not-evaluated resume with empty
`rank,group,score,category,requirement,rating,explanation,quote,evidence_confirmed,model`.
`evidence_confirmed` is `yes`/`no`; group is the enum value.

## 9. Storage

### 9.1 Schema (`storage/database.py`)

`async def connect(path: Path) -> aiosqlite.Connection` creates the parent dir, opens the connection, runs
`PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, and `CREATE TABLE IF NOT EXISTS` for:

```sql
sessions(id TEXT PRIMARY KEY, created_at TEXT NOT NULL, last_activity_at TEXT NOT NULL,
         vacancy_text TEXT, requirements_approved INTEGER NOT NULL DEFAULT 0)
requirements(id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
             position INTEGER NOT NULL, category TEXT NOT NULL, text TEXT NOT NULL, quote TEXT,
             quote_confirmed INTEGER, source TEXT NOT NULL, included INTEGER NOT NULL)
resumes(id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        position INTEGER NOT NULL, filename TEXT NOT NULL, text TEXT NOT NULL, text_hash TEXT NOT NULL, status TEXT NOT NULL, error TEXT, model TEXT, created_at TEXT NOT NULL,
        UNIQUE(session_id, text_hash))
ratings(resume_id INTEGER NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
        requirement_id INTEGER NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
        rating INTEGER NOT NULL, explanation TEXT NOT NULL, quote TEXT, evidence_confirmed INTEGER NOT NULL,
        PRIMARY KEY(resume_id, requirement_id))
```
Datetimes are ISO 8601 UTC strings.

### 9.2 Repository (`storage/repository.py`)

`class Repository(conn: aiosqlite.Connection, now: Callable[[], datetime])`. Every method is async and commits
before returning. Methods (returning domain models from 4.1):

```
create_session() -> Session
get_session(session_id) -> Session | None
touch_session(session_id) -> None                       # last_activity_at = now()
delete_session(session_id) -> None
delete_expired_sessions(ttl: timedelta) -> int
set_vacancy(session_id, text) -> None                    # also deletes requirements and resumes; approved = 0
set_requirements_approved(session_id, approved: bool) -> None
replace_requirements(session_id, items: Sequence[NewRequirement]) -> list[Requirement]
add_requirement(session_id, item: NewRequirement) -> Requirement
get_requirement(session_id, requirement_id) -> Requirement | None
list_requirements(session_id) -> list[Requirement]      # by position
update_requirement(requirement: Requirement) -> Requirement
delete_requirement(session_id, requirement_id) -> None
add_resume(session_id, item: NewResume) -> Resume
get_resume(session_id, resume_id) -> Resume | None
find_resume_by_hash(session_id, text_hash) -> Resume | None
list_resumes(session_id) -> list[Resume]                 # by position
count_resumes(session_id) -> int
delete_resume(session_id, resume_id) -> None
set_resume_status(resume_id, status, error: str | None = None, model: str | None = None) -> None
claim_next_pending(session_id) -> Resume | None
reset_processing() -> int
save_ratings(resume_id, drafts: Sequence[RatingDraft]) -> None   # replaces existing ratings of the resume
list_ratings(session_id) -> list[Rating]
```
`NewRequirement` and `NewResume` are frozen pydantic models in `storage/repository.py` with the entity fields minus
`id`, `session_id`, `position`, `created_at` (position = max + 1 in the session). Positions are not compacted on
delete.

### 9.3 Session lifetime

- Every request to `/api/sessions/{id}/…` loads the session; missing or expired (`now - last_activity_at >
  SESSION_TTL_HOURS`) → the expired one is deleted, 404 `session_not_found`. Otherwise `touch_session`.
- Lifespan: on startup `delete_expired_sessions` and `reset_processing`; a background task repeats
  `delete_expired_sessions` every 3600 s until shutdown.
- `DELETE /api/sessions/{id}` cancels a running evaluation first.

## 10. HTTP API

Base path `/api`. Errors: `AppError(status_code: int, code: str, message: str, headers: Mapping[str, str] | None =
None)`; handler returns `{"detail": {"code": code, "message": message}}` with `headers` set on the response.
FastAPI request-validation errors keep their default 422 format.
Error codes from sections 6 and 8 map to statuses: 404 `session_not_found`, `requirement_not_found`,
`resume_not_found`; 409 `vacancy_exists`, `no_vacancy`, `requirements_locked`, `requirements_not_approved`,
`category_full`, `no_included_requirements`, `resume_limit_reached`, `resume_processing`,
`invalid_state`; 413 `file_too_large`; 415 `unsupported_format`; 422 `unreadable_file`, `text_too_short`,
`text_too_long`, `invalid_requirement`; 502 `llm_failed` (ExtractionFailedError or LlmProviderError); 503
`llm_rate_limited` (LlmRateLimitError; `message` is `str(error)` from 7.1, and when `retry_after_seconds` is set the
response has a `Retry-After` header of `max(1, math.ceil(retry_after_seconds))`).

`create_app(settings: Settings | None = None, extraction_client: LlmProviderClient | None = None,
evaluation_client: LlmProviderClient | None = None, now=...) -> FastAPI`.
The lifespan opens the DB and builds `Repository`, the two clients (`OpenAiCompatibleClient(settings.extraction_llm)`
and `OpenAiCompatibleClient(settings.evaluation_llm)`, each unless given) and `EvaluationRunner` (with the evaluation
client), stored on `app.state`. `run_extraction` gets the extraction client. `api/dependencies.py` exposes them and `get_active_session`.

| Method & path | Body | Response | Notes |
|---|---|---|---|
| POST `/extract` | multipart `file` | `{text, char_count, max_chars}` | 5.1, 5.2; text_too_short check; not session-bound; saves nothing |
| POST `/sessions` | – | `{session_id}` 201 | |
| DELETE `/sessions/{id}` | – | 204 | |
| GET `/sessions/{id}` | – | `{session_id, has_vacancy, requirements_approved, resume_count, max_resumes}` | |
| PUT `/sessions/{id}/vacancy` | `{text, replace: bool=false}` | `{char_count}` | clean + 6 checks; existing vacancy and `replace=false` → `vacancy_exists`; replace cancels the runner |
| GET `/sessions/{id}/vacancy` | – | `{text}` | `no_vacancy` if none |
| POST `/sessions/{id}/requirements/extract` | – | `RequirementsOut` | 8.2 `run_extraction` |
| GET `/sessions/{id}/requirements` | – | `RequirementsOut` | |
| POST `/sessions/{id}/requirements` | `{category, text}` | `RequirementOut` 201 | |
| PATCH `/sessions/{id}/requirements/{rid}` | `{text?, category?, included?}` | `RequirementOut` | |
| DELETE `/sessions/{id}/requirements/{rid}` | – | 204 | |
| POST `/sessions/{id}/requirements/approve` | – | 204 | |
| POST `/sessions/{id}/resumes` | `{filename, text}` | `{resume: ResumeOut, duplicate}` 201 (200 if duplicate) | |
| GET `/sessions/{id}/resumes` | – | `[ResumeOut]` | |
| GET `/sessions/{id}/resumes/{rid}/text` | – | `{text}` | the text sent to the LLM (7.3 only removes delimiter tags) |
| DELETE `/sessions/{id}/resumes/{rid}` | – | 204 | |
| POST `/sessions/{id}/resumes/{rid}/retry` | – | `ResumeOut` | then `runner.start` |
| POST `/sessions/{id}/evaluation` | – | 202 | `requirements_not_approved`; `runner.start` |
| GET `/sessions/{id}/evaluation` | – | `{running, pending, processing, done, failed}` | |
| GET `/sessions/{id}/results` | – | `Results` | |
| GET `/sessions/{id}/results.csv` | – | `text/csv`, `Content-Disposition: attachment; filename="results.csv"` | |

`RequirementOut` = `Requirement` without `session_id`, plus `text_too_long: bool` (`len(text) >
allowed(MAX_REQUIREMENT_CHARS)`, computed at read time). `RequirementsOut = {items: [RequirementOut], limits:
{category: int}, approved: bool}`. `ResumeOut = {id, filename, char_count, status, error}`. All in `api/schemas.py`.

