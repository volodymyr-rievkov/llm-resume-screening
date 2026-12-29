# SPEC: Resume screening prototype, part `core`

Architecture, configuration, domain, text processing and limits (sections 2–6). Read [`SPEC.md`](SPEC.md) first: it holds the scope and the index of parts; section numbers are global.

## 2. Architecture

- **Backend:** FastAPI app (`llm_resume_screening.api`), async. Owns all logic and storage.
- **Frontend:** React single-page app in `frontend/` (section 11), a separate service with its own dependencies, tests
  and address. Talks to the backend **only over HTTP**; its API types are generated from the backend's OpenAPI schema
  and its limits come from `GET /api/config`, so neither is written twice.
- **Storage:** one SQLite file via `aiosqlite`, one shared connection opened in the FastAPI lifespan.
- **LLM:** `LlmProviderClient` protocol with one adapter, `OpenAiCompatibleClient` (`openai` SDK, `AsyncOpenAI`
  with a configurable `base_url`). Two clients, one per task (extraction, evaluation), each with its own provider
  settings (3.1). Default provider Groq, model `openai/gpt-oss-120b` for both. Switching a task to Gemini is
  env-only: `<T>_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`, key and model.
- **Single user, local.** No auth. The session id is in the frontend URL, and the browser remembers the last one (11.4).

Two services on `127.0.0.1`: the backend on port 8000, the frontend on port 5173, in containers or locally
([`dockerization`](../dockerization/SPEC.md)). The frontend's server (nginx in the container, Vite locally) passes `/api`
on to the backend, so the browser sees one origin and no CORS setup is needed.

### 2.1 Dependencies

Runtime (`uv add`): `fastapi`, `uvicorn`, `python-multipart`, `pydantic-settings`, `aiosqlite`, `openai`,
`pypdf[crypto]` (the extra brings `cryptography`, needed to open AES-encrypted PDFs, 5.1), `python-docx`, `httpx2`. `httpx2` is the HTTP client the `openai` SDK is typed against and is
used only for `OpenAiCompatibleClient` and its tests.
Dev (`uv add --dev`): `pytest-asyncio`, `polyfactory`, `httpx` (API test transport). The frontend's dependencies are in 11.1.
`pytest-asyncio` runs with `asyncio_mode = "auto"` in `[tool.pytest.ini_options]`. If a library has no type
information, add a `[[tool.mypy.overrides]]` with `ignore_missing_imports = true` for that module only.

### 2.2 File layout

```
src/llm_resume_screening/
  config.py                    Settings (backend)
  domain/models.py             enums and entities
  domain/rules.py              category limits and weights
  domain/scoring.py            share, score, group, counts, ranking
  text/extraction.py           file bytes -> raw text
  text/cleaning.py             raw text -> clean text
  text/quotes.py               quote normalization and existence check
  llm/client.py                LlmProviderClient protocol, LlmRequest, errors
  llm/openai_client.py         OpenAiCompatibleClient
  llm/retry.py                 call_with_retries
  llm/schemas.py               JSON schemas and response models
  llm/prompts.py               prompt texts and builders
  services/requirements_extractor.py
  services/resume_evaluator.py
  services/evaluation_runner.py
  services/requirements_service.py
  services/resumes_service.py
  services/results_service.py
  services/csv_export.py
  services/session_locks.py    one lock per session
  services/extraction_registry.py   running extractions
  storage/database.py          connect, schema creation
  storage/repository.py        Repository
  api/app.py                   create_app, lifespan
  services/errors.py           ErrorCode, AppError, default messages (no HTTP)
  api/errors.py                HTTP status per error code, exception handlers
  api/dependencies.py          request-scoped accessors
  api/schemas.py               request/response models
  api/routes/sessions.py | vacancy.py | requirements.py | resumes.py | evaluation.py | results.py | files.py | config.py | health.py
scripts/export_openapi.py      writes the OpenAPI schema for the frontend types (11.2)
frontend/                      React app, layout in 11.1
Dockerfile, frontend/Dockerfile, docker-compose.yml   see the dockerization spec
Makefile
.env.example
```

Every new package directory gets an empty `__init__.py`.

## 3. Configuration

### 3.1 Backend `Settings` (`config.py`)

`class Settings(BaseSettings)` with `model_config = SettingsConfigDict(env_file=".env", extra="ignore")`.
`def get_settings() -> Settings` is `functools.cache`-wrapped.

LLM settings are **per task**: one full set with the prefix `EXTRACTION_LLM_` (requirement extraction, 8.1) and
one with `EVALUATION_LLM_` (resume evaluation, 8.4), so each task may use its own provider, key and model. Field
names are the lower-cased env vars (e.g. `extraction_llm_model`).

| Env var (`<T>` = `EXTRACTION` or `EVALUATION`) | Type | Default | Note |
|---|---|---|---|
| `<T>_LLM_BASE_URL` | str | `https://api.groq.com/openai/v1` | OpenAI-compatible endpoint |
| `<T>_LLM_API_KEY` | SecretStr | required | provider key |
| `<T>_LLM_MODEL` | str | `openai/gpt-oss-120b` | model id |
| `<T>_LLM_REASONING_EFFORT` | Literal `low`/`medium`/`high` | `low` | passed as `reasoning_effort` |
| `<T>_LLM_MAX_OUTPUT_TOKENS` | int ≥ 256 | `4096` extraction, `8192` evaluation | `max_completion_tokens`; start values, tune on real calls (1.2 item 12) |
| `<T>_LLM_TIMEOUT_SECONDS` | float > 0 | `30` | per request; not retried (7.1); value from real calls (7.4) |
| `<T>_LLM_VALIDATION_RETRIES` | int ≥ 0 | `2` | extra attempts after an invalid response |
| `<T>_LLM_MAX_RETRIES` | int ≥ 0 | `2` | provider retries per call: 429s and transient errors share them (7.1) |
| `<T>_LLM_RETRY_WAIT_SECONDS` | float > 0 | `5` | longest wait before a retry, and the wait when the provider gives none (7.1) |

| Env var | Type | Default | Note |
|---|---|---|---|
| `EVALUATION_LLM_MAX_CONCURRENCY` | int ≥ 1 | `2` | parallel resume evaluations |
| `MAX_FILE_BYTES` | int > 0 | `5242880` | 5 MB, vacancy and resume files |
| `MAX_TEXT_CHARS` | int > 0 | `10000` | vacancy and resume text |
| `MIN_TEXT_CHARS` | int ≥ 1 | `50` | fewer non-whitespace chars = empty/scan |
| `MAX_RESUMES_PER_SESSION` | int ≥ 1 | `50` | |
| `MAX_REQUIREMENT_CHARS` | int ≥ 10 | `100` | requirement text |
| `MAX_QUOTE_CHARS` | int ≥ 10 | `150` | vacancy and resume quotes |
| `MAX_EXPLANATION_CHARS` | int ≥ 10 | `200` | rating explanation |
| `LENGTH_TOLERANCE_PERCENT` | int 0..50 | `5` | extra % over the three limits above that checks accept (4.2) |
| `SESSION_TTL_HOURS` | float > 0 | `24` | sliding inactivity TTL |
| `DATABASE_PATH` | Path | `data/app.db` | parent dir created on startup |

The two sets are read through one frozen model, also in `config.py`:
```python
class LlmProfile(BaseModel):   # model_config = ConfigDict(frozen=True)
    base_url: str
    api_key: SecretStr
    model: str
    reasoning_effort: Literal["low", "medium", "high"]
    max_output_tokens: int
    timeout_seconds: float
    validation_retries: int
    max_retries: int
    retry_wait_seconds: float

# on Settings:
@property
def extraction_llm(self) -> LlmProfile    # built from the extraction_llm_* fields
@property
def evaluation_llm(self) -> LlmProfile    # built from the evaluation_llm_* fields
```
Validation stays on the `Settings` fields (the constraints in the table); `LlmProfile` adds none.

### 3.2 Frontend

Limits come from `GET /api/config` (10). The two addresses are read from the same `.env` in the repository root, by the Vite
server only (11.1):

| Env var | Default | Note |
|---|---|---|
| `BACKEND_URL` | `http://127.0.0.1:8000` | local development only: where the Vite server passes `/api` on to |
| `FRONTEND_PORT` | `5173` | port of the frontend, local and in Docker, always on `127.0.0.1` |

- An empty or missing value means the default. A variable of the shell wins over the file (the end-to-end tests use this).
- No `VITE_` prefix: Vite would put such a variable into the code of the page. The page needs neither; it calls its own origin.
- Only these two names are read from the file, so the provider keys never reach the frontend's tooling.
- Intervals of the UI (polling, delay of the draft, warning in the last hour) are behaviour, not configuration: they stay constants in the code.

### 3.3 Other files

- `.env.example`: two sections, each opened by its own comment line, in this order: `# === Backend ===` with every variable from
  3.1, `# === Frontend ===` with every variable from 3.2. Each variable has its default and a one-line note; both API keys are empty
  (`EXTRACTION_LLM_API_KEY=`, `EVALUATION_LLM_API_KEY=`). `Settings` ignores the frontend section (`extra="ignore"`).
- `.gitignore`: add `data/` and `samples/`.

## 4. Domain

### 4.1 Models (`domain/models.py`)

All models are pydantic `BaseModel` with `model_config = ConfigDict(frozen=True)`.

```python
class Category(StrEnum): CRITICAL = "critical"; MUST_HAVE = "must_have"; NICE_TO_HAVE = "nice_to_have"
class RequirementSource(StrEnum): LLM = "llm"; MANUAL = "manual"
class ResumeStatus(StrEnum): PENDING = "pending"; PROCESSING = "processing"; DONE = "done"; FAILED = "failed"
class Group(StrEnum): ALL_CRITICAL_MET = "all_critical_met"; CRITICAL_PARTLY_MET = "critical_partly_met"; CRITICAL_NOT_FOUND = "critical_not_found"

class Session(BaseModel):
    id: str                        # uuid4 hex
    created_at: datetime           # UTC, tz-aware
    last_activity_at: datetime
    vacancy_name: str | None       # set together with vacancy_text (8.10)
    vacancy_text: str | None

class Requirement(BaseModel):
    id: int
    session_id: str
    position: int                  # insertion order within the session, 1-based
    category: Category
    text: str
    quote: str | None              # None for manual
    quote_confirmed: bool | None   # None for manual
    source: RequirementSource      # LLM = extracted and unchanged; MANUAL = added or its text edited by the user
    included: bool                 # computed from the order (8.2); True = evaluated

class Resume(BaseModel):
    id: int
    session_id: str
    position: int                  # upload order, 1-based
    filename: str                  # shown in UI only, never sent to the LLM
    text: str                      # cleaned; exactly what is sent to the LLM
    text_hash: str                 # sha256 hex of `text`
    status: ResumeStatus
    error: str | None              # human-readable, set when FAILED
    model: str | None              # LLM model of the latest evaluation that gave ratings
    shortened: bool                # the user agreed to cut the text to the limit (8.3)
    created_at: datetime

class RatingDraft(BaseModel):      # evaluator output, not yet tied to a resume (8.4)
    requirement_id: int
    rating: Literal[0, 1, 2]
    explanation: str
    quote: str | None              # None when rating == 0
    evidence_confirmed: bool       # True when rating == 0

class Rating(RatingDraft):         # a stored rating: the draft plus its resume
    resume_id: int
```

`Requirement.included`: extraction can return more items than a category limit (4.2). Items past the limit are
stored with `included=False` instead of being dropped; the UI shows them below a line and the recruiter can
drag them above it at any time (8.2). Only included requirements count toward limits and are sent for evaluation.
`models.py` carries a one-line comment on `included` pointing here.

### 4.2 Rules (`domain/rules.py`)

```python
CATEGORY_LIMITS: Final[Mapping[Category, int]] = {CRITICAL: 5, MUST_HAVE: 10, NICE_TO_HAVE: 5}
CATEGORY_WEIGHTS: Final[Mapping[Category, float]] = {CRITICAL: 0.50, MUST_HAVE: 0.35, NICE_TO_HAVE: 0.15}
```
Limits apply to **included** requirements only.

```python
def allowed_chars(limit: int, tolerance_percent: int) -> int:   # limit * (100 + tolerance_percent) // 100
```
Length tolerance: every length check of requirement text, quote and explanation (8.1, 8.2, 8.4, 10) accepts
`len(x) <= allowed_chars(MAX_<X>_CHARS, LENGTH_TOLERANCE_PERCENT)`, written **`allowed(MAX_<X>_CHARS)`** below
(defaults: 100 → 105, 150 → 157, 200 → 210). Prompts and reason texts (7.3) always name the base limit. The
tolerance never applies to `MAX_TEXT_CHARS`, `MIN_TEXT_CHARS`, file sizes or quote matching (`quote_exists` stays
exact).

### 4.3 Scoring (`domain/scoring.py`)

```python
class CategoryCount(BaseModel, frozen): met: int; total: int   # met = ratings equal to 2

def category_share(ratings: Sequence[int]) -> float | None
    # sum(ratings) / (2 * len(ratings)); None when empty
def compute_score(ratings: Mapping[Category, Sequence[int]]) -> float
    # 100 * Σ w'_c * share_c over non-empty categories, w'_c = w_c / Σ w of non-empty categories.
    # Raises ValueError when every category is empty. Not rounded.
def determine_group(critical_ratings: Sequence[int]) -> Group
    # empty or all 2 -> ALL_CRITICAL_MET; any 0 -> CRITICAL_NOT_FOUND; else CRITICAL_PARTLY_MET
def count_by_category(ratings: Mapping[Category, Sequence[int]]) -> dict[Category, CategoryCount]
    # every Category key present; empty category -> CategoryCount(met=0, total=0)
def ranking_key(group: Group, score: float, position: int) -> tuple[int, float, int]
    # (group order A=0,B=1,C=2, -score, position); ascending sort gives the ranked list
```

Worked examples (must be unit tests):
- Critical [2,2,1], Must [2,1,0,2], Nice [0,0] → shares 5/6, 5/8, 0 → score 100·(0.5·5/6 + 0.35·5/8) = 63.541666….
- Critical [2,2], Must [1,1,0,0], Nice [] → weights 0.5/0.85, 0.35/0.85 → 100·(0.588235…·1 + 0.411764…·0.25) =
  69.117647…; group ALL_CRITICAL_MET.
- Critical [2,0], Must [2,2,2,2], Nice [] → 70.588235…; group CRITICAL_NOT_FOUND; ranks after the previous one.
- Only Nice [2] → 100.0. All empty → ValueError.
- Group: [] → A; [2,2] → A; [2,1] → B; [1,1] → B; [2,0] → C; [1,0] → C.

`evidence_confirmed=False` ratings count in the score like any other rating.

## 5. Text processing

### 5.1 Extraction (`text/extraction.py`)

```python
SUPPORTED_EXTENSIONS: Final = frozenset({".txt", ".md", ".pdf", ".docx"})

class ExtractionError(Exception):          # base; carries `code: str` and a human message
class UnsupportedFormatError(ExtractionError)   # code "unsupported_format"
class FileTooLargeError(ExtractionError)        # code "file_too_large"
class UnreadableFileError(ExtractionError)      # code "unreadable_file"

def extract_text(filename: str, data: bytes, max_bytes: int) -> str
```
- Order: size check (`len(data) > max_bytes` → FileTooLargeError) → extension (lower-cased `Path(filename).suffix`;
  not in the set → UnsupportedFormatError) → format reader.
- `.txt`/`.md`: bytes that start with a UTF-16 BOM (`codecs.BOM_UTF16_LE` or `codecs.BOM_UTF16_BE`) are decoded as
  `utf-16`; everything else as `utf-8-sig`, then on `UnicodeDecodeError` as `cp1251`. A failed last decode, or a
  decoded text that contains `"\0"` (UTF-16 without a BOM, UTF-32, a renamed binary file), → UnreadableFileError
  "The text file cannot be decoded.": cp1251 accepts almost any byte, so without the NUL check such files became
  unreadable text with no error.
- **Unpacking limit:** `max_bytes` also bounds what one PDF or DOCX may unpack to, because a small compressed file
  can expand to gigabytes (a "zip bomb") before any text length check runs. Over the limit →
  FileTooLargeError ("The PDF file is too large when unpacked." / "The DOCX file is too large when unpacked."),
  never UnreadableFileError.
- `.pdf`: `pypdf.PdfReader(BytesIO(data))` inside `pypdf.apply_configuration(...)` that sets every pypdf
  decompression limit (`maximum_declared_stream_length`, `array_based_stream_maximum_output_length` and every
  `*_maximum_output_length` field of `pypdf.Configuration`) to `max_bytes`; `pypdf.errors.LimitReachedError` →
  FileTooLargeError. Join `page.extract_text() or ""` with `"\n"`, page by page; once the text collected so far is
  longer than `max_bytes` characters → FileTooLargeError (pages that share one large stream). pypdf itself catches
  the limit inside a form XObject (and never unpacks a page without fonts), logging a warning and skipping that
  content: memory stays bounded, the text is just missing (an empty result then fails `text_too_short`). Accepted;
  no detection of pypdf's warnings. An encrypted file (`reader.is_encrypted`) is opened with the empty user
  password: `reader.decrypt("") is pypdf.PasswordType.NOT_DECRYPTED` → UnreadableFileError "The PDF file is
  encrypted."; otherwise it is read as usual. Such files (only copy or print restrictions) open in any viewer
  without a password.
- `.docx`: first open the archive with `zipfile.ZipFile`; when the sum of `file_size` over all entries is over
  `max_bytes` → FileTooLargeError (python-docx loads every part into memory; `zipfile` never unpacks an entry past
  its declared size, a lying entry fails its CRC → UnreadableFileError). Then `docx.Document(BytesIO(data))`;
  the text of every `w:p` in the body in document order, joined with `"\n"`. Walking the XML covers what
  `document.paragraphs` and `row.cells` miss or repeat: content controls (`w:sdt`, block and inline), nested tables,
  text boxes, merged cells (each once). A paragraph's text is the joined `text` of the `w:r` elements whose nearest
  `w:p` ancestor is that paragraph (a text box is a paragraph inside a run). Runs inside `mc:Fallback` or
  `w:moveFrom`, at any depth, are skipped: Word stores the same text a second time there (the fallback of `mc:Choice`,
  the old place of a tracked move). A skipped paragraph leaves an empty line. Headers and footers are not read.
  ```python
  _REPEATED: Final = ("{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback", qn("w:moveFrom"))

  def _belongs_to(run, paragraph) -> bool:
      nearest = next(run.iterancestors(qn("w:p")))
      return nearest is paragraph and next(run.iterancestors(*_REPEATED), None) is None

  def _paragraph_text(paragraph) -> str:
      return "".join(run.text for run in paragraph.iter(qn("w:r")) if _belongs_to(run, paragraph))

  # in _read_docx, body = document.element.body:
  parts = [_paragraph_text(p) for p in body.iter(qn("w:p"))]
  ```
- Damaged files raise many exception types from the parsers (pypdf, python-docx, zipfile, lxml), so **any
  other `Exception` raised while reading a PDF or DOCX** → UnreadableFileError ("The PDF file cannot be read." /
  "The DOCX file cannot be read."). The FileTooLargeError cases above are not turned into UnreadableFileError.
- Returns raw text; no cleaning, no length checks.

### 5.2 Cleaning (`text/cleaning.py`)

`def replace_lone_surrogates(text: str) -> str` replaces every code point U+D800–U+DFFF with U+FFFD. Such code
points come from JSON escapes like `"\ud800"` or from parsers; they cannot be encoded as UTF-8, so storing or
returning them failed with a 500. Used by `clean_text` and by the API request text fields (10).

`def clean_text(raw: str) -> str`, applied in this order:
0. `replace_lone_surrogates(raw)`.
1. `unicodedata.normalize("NFKC", …)` (splits PDF ligatures, unifies width forms).
2. `\r\n` and `\r` → `\n`.
3. Remove control characters (Unicode category `Cc`) except `\n` and `\t`; remove zero-width chars
   `\u200b \u200c \u200d \ufeff`; replace soft hyphen `\u00ad` with nothing.
   Then NFKC once more: a letter and its accent may have been separated by a removed character.
4. `\t` and runs of horizontal whitespace (`[^\S\n]+`) → one space.
5. Strip spaces at the start and end of each line.
6. Three or more consecutive `\n` → `\n\n`.
7. Strip the whole string.

Punctuation is never removed (`C++`, `C#`, `.NET`, `Node.js` survive). Idempotent: `clean_text(clean_text(x)) ==
clean_text(x)` must be a test.

`def count_meaningful_chars(text: str) -> int` returns the number of non-whitespace characters.

### 5.3 Quotes (`text/quotes.py`)

```python
def normalize_for_match(text: str) -> str
def quote_exists(quote: str, source: str) -> bool
def find_quote(quote: str, source: str) -> tuple[int, int] | None    # start, end (exclusive) of the first match
```
- Normalization: first `unicodedata.normalize("NFKC", …)`, because stored texts went through it (5.2) and the model's
  quote did not: the source has `No` and `...` where the model may write `№` and `…`. Then map `“ ” „ ‟ « » ″` → `"`, `‘ ’ ‚ ‛ ′ `` ` `` → `'`, the dashes U+2010 `‐`, U+2011 `‑`
  (non-breaking hyphen), U+2012 `‒`, U+2013 `–`, U+2014 `—`, U+2212 `−` → `-`, then `re.sub(r"\s+", " ", …)`, then
  strip. NFKC turns `″` into two `′`, so it matches as `''`, on both sides alike. The dash rule exists because models often write U+2011 where the source has `-` (seen on real calls, 7.4).
- `quote_exists`: normalized quote non-empty **and** a substring of the normalized source. Case-sensitive. No fuzzy
  matching; line-break hyphenation and other differences make the quote not found.
- `find_quote`: for a **stored** source (already NFKC, 5.2). The character map replaces one character by one, so offsets in
  the mapped source are offsets in the source itself. The normalized quote is split at spaces, each word goes through
  `re.escape`, the words are joined with `\s+`, and the pattern is searched in the mapped source. Empty quote → None. For a stored
  source it finds a place exactly when `quote_exists` is True.

## 6. Limits and validation summary

| Check | Where | Result |
|---|---|---|
| File bytes > `MAX_FILE_BYTES` | `/files/text` | 413 `file_too_large` |
| PDF/DOCX unpacks to > `MAX_FILE_BYTES` (5.1) | `/files/text` | 413 `file_too_large` |
| Extension not supported | `/files/text` | 415 `unsupported_format` |
| File cannot be parsed | `/files/text` | 422 `unreadable_file` |
| Clean text has < `MIN_TEXT_CHARS` meaningful chars | `/files/text`, vacancy and resume submit | 422 `text_too_short` |
| Clean text > `MAX_TEXT_CHARS` | vacancy and resume submit | 422 `text_too_long` |
| Over-limit text at `/files/text` | `/files/text` | **not an error**: the UI asks the user to shorten it (11.5, 11.7) |
| Resume text hash already in the session | resume submit | 200, `duplicate=true`, nothing stored |
| Resume count ≥ `MAX_RESUMES_PER_SESSION` | resume submit | 409 `resume_limit_reached` |

Nothing is ever cut without the user's explicit action: a skill named at the end of a silently cut resume would be
rated "not found". A resume cut with the user's consent is marked `shortened` everywhere its score is shown.

