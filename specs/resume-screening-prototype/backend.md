# SPEC: Resume screening prototype, part `backend`

Services, storage and HTTP API (sections 8–10). Read [`SPEC.md`](SPEC.md) first: it holds the scope and the index of parts; section numbers are global.

## 8. Services

### 8.1 Requirement extraction (`services/requirements_extractor.py`)

```python
class ExtractedRequirement(BaseModel, frozen): category: Category; text: str; quote: str | None; quote_confirmed: bool
class ExtractionFailedError(Exception)   # no structurally valid extraction within the attempts; always raised with
                                         # the message "The model did not return a valid requirements list after retries."

async def extract_requirements(client, vacancy_text: str, settings: Settings, sleep=asyncio.sleep) -> list[ExtractedRequirement]
```
Uses `settings.extraction_llm` (7.1). `attempts = 1 + validation_retries`, shared by the extraction request and
repair requests. `LlmError` propagates.
1. **Extraction:** send the extraction request until a structurally valid response arrives, each try consuming an
   attempt. None within the attempts → `ExtractionFailedError`. A response with zero items in total (all three
   arrays empty) counts as structurally invalid: it consumes the attempt like a schema error. One or two empty
   arrays are fine (zero critical requirements is allowed). The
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
4. **After the attempts:** items whose text is empty are dropped; when none remain → `ExtractionFailedError`, so a
   (re-)extraction never replaces the list with nothing (8.2 step 1). Every other item is kept as is, never cut:
   `quote_confirmed = False` if a quote problem remains, else True. A quote that is empty after stripping (e.g. `" "`)
   is returned as `None` (still `quote_confirmed=False`). A text over `allowed(MAX_REQUIREMENT_CHARS)` stays and is
   flagged by the API (`text_too_long`, 10) as a warning; it does not block approval (8.2).
5. Returns items in the flattened order. The caller (8.2) applies category limits (the model may still exceed them).

### 8.2 Requirements service (`services/requirements_service.py`)

```python
async def run_extraction(repo, client, runner: EvaluationRunner, session: Session, settings, *, replace: bool = False, sleep=asyncio.sleep) -> list[Requirement]   # client = extraction client
async def add_requirement(repo, session, category: Category, text: str, settings) -> Requirement
async def update_requirement(repo, session, requirement_id: int, *, text: str | None, category: Category | None, included: bool | None, settings) -> Requirement
async def delete_requirement(repo, session, requirement_id: int) -> None
async def approve_requirements(repo, session, settings) -> None
```
- `run_extraction`: requires a vacancy (`no_vacancy`). When the requirements are approved it also requires
  `replace=True`, else 409 `requirements_approved` (the UI then warns that all scores are lost and every resume is
  evaluated again, and repeats with `replace=True`); before approval `replace` is ignored. Order: (1) call 8.1 (an
  LLM error propagates and nothing has changed); (2) `await runner.cancel(session.id)`; (3) `repo.replace_requirements`
  with the items in returned order, `source=LLM`; per category the first `CATEGORY_LIMITS[c]` items get
  `included=True`, the rest `included=False`. `replace_requirements` (9.2) also deletes all ratings, sets every resume
  of the session PENDING and clears the approval, so a re-extraction starts the review and evaluation from scratch.
  Before approval there are no ratings and no evaluated resumes, so the same call is a plain replace.
- `add_requirement`: text stripped, 1..`allowed(MAX_REQUIREMENT_CHARS)` chars (else 422 `invalid_requirement`); category
  must have room (`category_full`); stored with `source=MANUAL`, `quote=None`, `quote_confirmed=None`,
  `included=True`.
- `update_requirement`: same text rule for a new text. A text equal to the stored one after stripping is not a
  change: it skips the length check and keeps the stored text, so an over-long extracted requirement can still be
  excluded or moved while the UI sends its unchanged text. The resulting (category, included) must fit the limit,
  counting the other included requirements (`category_full`). `source`, `quote` and `quote_confirmed` never change.
- Manual mutations (add, update, delete) and approval require `requirements_approved == False`
  (`requirements_locked`). After approval the requirements change only through a re-extraction (above) or a new
  vacancy; editing approved requirements while keeping the ratings is deferred (items 5, 6).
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
- `delete_resume`: 409 `resume_processing` when PROCESSING; deletes the resume and its ratings. The runner claims
  resumes without the session lock (8.8), so the repository delete is conditional (9.2): when it reports the resume
  as PROCESSING (claimed after the check), the answer is 409 `resume_processing` too.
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
    async def cancel_all(self) -> None              # cancels and awaits every running task (app shutdown, 9.3)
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
- **Any other exception** (not `EvaluationFailedError`, not cancellation) while processing a resume sets it FAILED
  with the fixed error `"Unexpected error during evaluation."` (the exception text is not shown) and the batch
  continues. If that status write itself raises, the exception propagates and ends the task (the `TaskGroup`
  cancels the other workers, whose resumes go back to PENDING as on cancel). Before the task ends with that error it
  calls `repo.reset_processing(session_id)` (errors of this call are suppressed; the original exception still
  propagates), so the resume is not left PROCESSING until a server restart. This is safe because a session has one
  task at a time and its workers have all stopped.
- Resumes set to PENDING while the task runs (retry, new upload) are picked up by running workers.
- **`start` while a task runs** (it may be stopping: workers already got None) records a restart request for the
  session. When the task ends without being cancelled and without a rate-limit stop, and a restart was requested,
  the runner starts a new task for the session at once. A task that stopped for a rate limit drops the request
  (made before or during the stop): restarting would claim more resumes and fail them on the same limit. The
  PENDING resumes wait until the user starts evaluation again. `_run` returns `True` when it stopped for a rate
  limit, else `False`; the done callback reads it only when the task neither was cancelled nor raised. A task
  that raised still honours a restart request. `cancel`/`cancel_all` clear the request.
- Each task first reads the session; when it is gone or its requirements are not approved, the task ends
  without claiming.
- On cancel, a resume left in PROCESSING is set back to PENDING.
- App startup: `repo.reset_processing()` (no session id) sets every PROCESSING resume to PENDING.
- Evaluation start requires approved requirements (`requirements_not_approved`).

### 8.6 Results (`services/results_service.py`)

```python
class RatingView(BaseModel, frozen): requirement_id: int; category: Category; requirement_text: str; rating: int; explanation: str; quote: str | None; evidence_confirmed: bool
class CandidateResult(BaseModel, frozen): resume_id: int; filename: str; model: str; rank: int; group: Group; score: float; counts: dict[Category, CategoryCount]; unconfirmed_count: int; ratings: list[RatingView]
class PendingCandidate(BaseModel, frozen): resume_id: int; filename: str; status: ResumeStatus; error: str | None
class Results(BaseModel, frozen): evaluated: list[CandidateResult]; not_evaluated: list[PendingCandidate]

async def build_results(repo, session) -> Results
```
- `evaluated`: DONE resumes. Score, group and counts are computed at read time from the stored ratings and the
  current included requirements (4.3). Sorted by `ranking_key`; `rank` is 1-based. `score` rounded to 2 decimals
  **after** sorting. `ratings` ordered like the LLM ids (7.3).
- `model` of a candidate is the model stored on its resume when it was rated (set with DONE, 8.5), not the
  currently configured one.
- Resumes, requirements and ratings are read with one repository call (`read_results_inputs`, 9.2), i.e. in one
  transaction, so a concurrent re-extraction is seen either fully or not at all.
- `not_evaluated`: every other resume by `position`.

### 8.7 CSV export (`services/csv_export.py`)

`def results_to_csv(results: Results) -> str`. `csv` module, `\r\n` line ends; the route encodes `utf-8-sig`.
Header: `rank,resume,status,group,score,category,requirement,rating,explanation,quote,evidence_confirmed,model,error`.
One row per (evaluated candidate, rating), in rank then rating order; one row per not-evaluated resume with empty
`rank,group,score,category,requirement,rating,explanation,quote,evidence_confirmed,model`.
`evidence_confirmed` is `yes`/`no`; group is the enum value; `model` is the candidate's `model` (8.6).
**Formula injection:** every text cell (`resume`, `requirement`, `explanation`, `quote`, `error`, `model`) that
starts with `=`, `+`, `-`, `@`, a tab or a carriage return is written with a leading `'` (CSV only; the JSON results
keep the text verbatim).

### 8.8 Session lock (`services/session_locks.py`)

```python
class SessionLocks:
    def hold(self, repo, session_id: str) -> AbstractAsyncContextManager[Session]
```
- One `asyncio.Lock` per session id, kept in a `weakref.WeakValueDictionary` (a lock lives only while someone holds
  or waits for it). `hold` acquires the session's lock, then reads the session again (`repo.get_session`; gone →
  404 `session_not_found`) and yields this fresh `Session`; checks made inside use it, not the one loaded before the
  lock.
- Every route that changes a session runs its service call inside `hold`: `DELETE /sessions/{id}`, `PUT vacancy`,
  requirements extract/add/patch/delete/approve, resumes add/delete/retry, `POST evaluation`. So a check and the
  write it guards never interleave with another change of the same session (approve during an extraction, two
  uploads of the same file, a double retry, edits racing approval, a vacancy replaced during an extraction).
  Reads (GET routes) and the runner's own writes do not take it.
- An extraction holds the lock during its LLM call, so other changes of that session wait for it; other sessions
  are not affected. One `SessionLocks` per app, created in `create_app` and stored on `app.state`.

## 9. Storage

### 9.1 Schema (`storage/database.py`)

`async def connect(path: Path) -> aiosqlite.Connection` creates the parent dir, opens the connection, runs
`PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, and `CREATE TABLE IF NOT EXISTS` for the tables below.
If any step after opening raises (e.g. the file is not an SQLite database), it closes the connection (errors of the
close are suppressed) and re-raises the original exception, so no connection thread keeps the process alive:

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
before returning. **Each public method is one transaction:** it runs its statements and the commit while holding
one `asyncio.Lock` per `Repository` (the connection is shared, so this keeps another coroutine's statements and
commit out of a multi-statement method), and on any exception it rolls back and re-raises. Private helpers never take
the lock (it is not reentrant); a public method never calls another public method. Methods (returning domain
models from 4.1):

```
create_session() -> Session
get_session(session_id) -> Session | None
touch_session(session_id) -> None                       # last_activity_at = now()
delete_session(session_id) -> None
delete_expired_sessions(ttl: timedelta) -> int
set_vacancy(session_id, text) -> None                    # also deletes requirements and resumes; approved = 0
set_requirements_approved(session_id, approved: bool) -> None
replace_requirements(session_id, items: Sequence[NewRequirement]) -> list[Requirement]  # also: ratings deleted (cascade),
                                                         # every resume PENDING with error/model None, approved = 0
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
delete_resume(session_id, resume_id) -> bool               # deletes unless PROCESSING; False = not deleted
set_resume_status(resume_id, status, error: str | None = None, model: str | None = None) -> None
claim_next_pending(session_id) -> Resume | None
reset_processing(session_id: str | None = None) -> int   # PROCESSING -> PENDING; all sessions when None (8.5)
save_ratings(resume_id, drafts: Sequence[RatingDraft]) -> None   # replaces existing ratings of the resume
list_ratings(session_id) -> list[Rating]
read_results_inputs(session_id) -> ResultsInputs          # resumes, requirements, ratings of the session, one transaction
```
`ResultsInputs` is a frozen model in `storage/repository.py`: `resumes: list[Resume]` (by position),
`requirements: list[Requirement]` (by position), `ratings: list[Rating]`.
`NewRequirement` and `NewResume` are frozen pydantic models in `storage/repository.py` with the entity fields minus
`id`, `session_id`, `position`, `created_at` (position = max + 1 in the session). Positions are not compacted on
delete.

### 9.3 Session lifetime

- Every request to `/api/sessions/{id}/…` loads the session; missing or expired (`now - last_activity_at >
  SESSION_TTL_HOURS`) → the expired one is deleted, 404 `session_not_found`. Otherwise `touch_session`.
- Lifespan: on startup `delete_expired_sessions` and `reset_processing`; a background task repeats
  `delete_expired_sessions` every 3600 s until shutdown; an exception in one pass does not end the loop (the next
  pass runs as usual) and never reaches shutdown. Everything after `connect` runs in `try`/`finally`, so a failing
  startup still closes the connection. On shutdown, in this order: cancel and await the cleanup
  task, `await runner.cancel_all()` (so cancelled workers set their resumes back to PENDING while the connection is
  open), close the connection.
- `DELETE /api/sessions/{id}` cancels a running evaluation first.

## 10. HTTP API

Base path `/api`. Every router sets its path in `APIRouter(prefix=...)` (`/sessions`, `/sessions/{session_id}/…`,
`/extract`) and uses relative paths (`""`, `"/{id}"`).

**Errors** are split so that services know error codes but not HTTP:
- `services/errors.py` (no FastAPI or HTTP import):
  ```python
  class ErrorCode(StrEnum)   # value == the wire code; one member per code in the table below
  DEFAULT_MESSAGES: Final[Mapping[ErrorCode, str]]   # only the codes with a fixed message (table)
  class AppError(Exception):
      def __init__(self, code: ErrorCode, message: str | None = None, headers: Mapping[str, str] | None = None)
      # message None -> DEFAULT_MESSAGES[code]; attributes code, message, headers
  ```
  Raise sites pass only the code when the message is fixed, and the message only when it is dynamic (it names a
  limit, a category or a subject). No raise site contains an HTTP status.
- `api/errors.py`: `HTTP_STATUS: Final[Mapping[ErrorCode, HTTPStatus]]`, one entry for every `ErrorCode` member;
  `app_error_handler` returns `HTTP_STATUS[error.code]` with `{"detail": {"code": error.code, "message":
  error.message}}` and `headers` set on the response. `llm_error_to_app_error` and `llm_error_handler` as before
  (now `AppError(ErrorCode.LLM_RATE_LIMITED, str(error), headers)` / `AppError(ErrorCode.LLM_FAILED, str(error))`).
  `EXTRACTION_ERROR_TYPES = (FileTooLargeError, UnsupportedFormatError, UnreadableFileError)` (5.1) and
  `extraction_error_handler` → `AppError(ErrorCode(error.code), str(error))`; `create_app` registers it for each
  type, so `/extract` has no `try`/`except`.
- FastAPI request-validation errors keep their default 422 format.
- HTTP statuses in `src` are written as `http.HTTPStatus` members (`HTTP_STATUS`, route `status_code=` and
  `Response(status_code=...)`), never bare numbers; tests keep literal numbers (the wire format).

| Code | HTTP | Fixed message (`DEFAULT_MESSAGES`) or source of the dynamic one |
|---|---|---|
| `session_not_found` | 404 | "Session not found." |
| `requirement_not_found` | 404 | "Requirement not found." |
| `resume_not_found` | 404 | "Resume not found." |
| `vacancy_exists` | 409 | "The session already has a vacancy." |
| `no_vacancy` | 409 | "The session has no vacancy." |
| `requirements_locked` | 409 | "Requirements are approved and can no longer change." |
| `requirements_approved` | 409 | "Requirements are approved; confirm re-extraction to replace them." |
| `requirements_not_approved` | 409 | "Approve the requirements before evaluating." |
| `no_included_requirements` | 409 | "Include at least one requirement before approving." |
| `resume_processing` | 409 | "The resume is being evaluated." |
| `invalid_state` | 409 | "Only failed resumes can be retried." |
| `category_full` | 409 | dynamic: "Category {category} already has {limit} items." |
| `resume_limit_reached` | 409 | dynamic: "At most {n} resumes per session." |
| `file_too_large` | 413 | dynamic: `str(error)` from 5.1 |
| `unsupported_format` | 415 | dynamic: `str(error)` from 5.1 |
| `unreadable_file` | 422 | dynamic: `str(error)` from 5.1 |
| `text_too_short` | 422 | dynamic: "The {subject} text is empty or too short (scanned file?)." |
| `text_too_long` | 422 | dynamic: "The {subject} text exceeds {max} characters." |
| `invalid_requirement` | 422 | dynamic: "Requirement text must be 1 to {limit} characters." |
| `llm_failed` | 502 | dynamic: `str(error)` (ExtractionFailedError or LlmProviderError) |
| `llm_rate_limited` | 503 | dynamic: `str(error)` from 7.1; `Retry-After` of `max(1, math.ceil(retry_after_seconds))` when set |

The wire format (status, code, message, headers) is the same as before this split.

`create_app(settings: Settings | None = None, extraction_client: LlmProviderClient | None = None,
evaluation_client: LlmProviderClient | None = None, now=..., sleep=asyncio.sleep) -> FastAPI`. The hourly cleanup (9.3)
waits through `sleep`.
The lifespan opens the DB and builds `Repository`, the two clients (`OpenAiCompatibleClient(settings.extraction_llm)`
and `OpenAiCompatibleClient(settings.evaluation_llm)`, each unless given) and `EvaluationRunner` (with the evaluation
client), stored on `app.state`, plus `SessionLocks` (8.8). `run_extraction` gets the extraction client. `api/dependencies.py` exposes them and `get_active_session`.

| Method & path | Body | Response | Notes |
|---|---|---|---|
| POST `/extract` | multipart `file` | `{text, char_count, max_chars}` | 5.1, 5.2; reads at most `MAX_FILE_BYTES + 1` bytes of the upload, runs `extract_text` in `asyncio.to_thread`; text_too_short check; not session-bound; saves nothing |
| POST `/sessions` | – | `{session_id}` 201 | |
| DELETE `/sessions/{id}` | – | 204 | |
| GET `/sessions/{id}` | – | `{session_id, has_vacancy, requirements_approved, resume_count, max_resumes}` | |
| PUT `/sessions/{id}/vacancy` | `{text, replace: bool=false}` | `{char_count, changed}` | clean + 6 checks; cleaned text equal to the stored vacancy → 200 `changed=false`, nothing else happens (whatever `replace` is); a different text with an existing vacancy and `replace=false` → `vacancy_exists`; replace cancels the runner; stored → `changed=true` |
| GET `/sessions/{id}/vacancy` | – | `{text}` | `no_vacancy` if none |
| POST `/sessions/{id}/requirements/extract` | `{replace: bool=false}` (body optional) | `RequirementsOut` | 8.2 `run_extraction`; approved and `replace=false` → `requirements_approved` |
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
{category: int}, approved: bool}`. `ResumeOut = {id, filename, char_count, status, error}`. All in `api/schemas.py`,
which also builds them from domain objects (routers keep no mapping helpers):
`RequirementOut.from_domain(requirement: Requirement, settings: Settings) -> RequirementOut`,
`RequirementsOut.from_domain(requirements: Sequence[Requirement], *, approved: bool, settings: Settings) ->
RequirementsOut` (`limits = dict(CATEGORY_LIMITS)`), `ResumeOut.from_domain(resume: Resume) -> ResumeOut`
(`char_count = len(resume.text)`); all `classmethod`s.
Every request text field (`VacancyIn.text`, `RequirementIn.text`, `RequirementPatch.text`, `ResumeIn.filename`,
`ResumeIn.text`) has the type `SafeText = Annotated[str, AfterValidator(replace_lone_surrogates)]` (5.2): the JSON
parser accepts escapes like `"\ud800"`, which cannot be stored or sent as UTF-8.

