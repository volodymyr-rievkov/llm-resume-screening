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
repair requests. An `LlmError` during the extraction request (step 1) propagates; during a repair it does not (step 3).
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
   is classified again; items without a fix keep their problems. Duplicate and unknown ids are ignored. A fix whose
   text is empty after stripping is ignored too, so a repair never removes a usable item.
   An `LlmError` from a repair request ends the repairs: the items collected so far go to step 4, so a failed
   follow-up call never discards a valid extraction.
4. **After the attempts:** items whose text is empty are dropped; when none remain → `ExtractionFailedError`, so a
   (re-)extraction never replaces the list with nothing (8.2 step 1). Every other item is kept as is, never cut:
   `quote_confirmed = False` if a quote problem remains, else True. A quote that is empty after stripping (e.g. `" "`)
   is returned as `None` (still `quote_confirmed=False`). A text over `allowed(MAX_REQUIREMENT_CHARS)` stays and is
   flagged by the API (`text_too_long`, 10) as a warning; it does not block evaluation.
5. Returns items in the flattened order. The caller (8.2) applies category limits (the model may still exceed them).

### 8.2 Requirements service (`services/requirements_service.py`)

```python
async def run_extraction(repo, client, runner: EvaluationRunner, session: Session, settings, *, replace: bool = False, sleep=asyncio.sleep) -> list[Requirement]   # client = extraction client
async def add_requirement(repo, runner, session, category: Category, text: str, settings) -> Requirement
async def update_requirement(repo, runner, session, requirement_id: int, *, text: str | None, category: Category | None, included: bool | None, settings) -> Requirement
async def delete_requirement(repo, runner, session, requirement_id: int) -> None
```
Requirements can be changed at any time; there is no approval step. Fairness (all ranked candidates rated on the same
requirements) comes from the resume status: a resume is DONE only while every included requirement has a rating (9.2).

- `run_extraction`: requires a vacancy (`no_vacancy`). When the session already has any requirement (extracted or
  manual) it also requires `replace=True`, else 409 `requirements_exist`, checked before the LLM call: the UI warns
  that all requirements and ratings are lost and repeats with `replace=True`. Order: (1) call 8.1 (an error
  propagates and nothing has changed); (2) `await runner.cancel(session.id)`; (3) `repo.replace_requirements`
  with the items in returned order, `source=LLM`; per category the first `CATEGORY_LIMITS[c]` items get
  `included=True`, the rest `included=False`. `replace_requirements` (9.2) also deletes all ratings and sets every
  resume of the session PENDING.
- `add_requirement`: text stripped, 1..`allowed(MAX_REQUIREMENT_CHARS)` chars (else 422 `invalid_requirement`); category
  must have room (`category_full`); stored with `source=MANUAL`, `quote=None`, `quote_confirmed=None`,
  `included=True`.
- `update_requirement`: same text rule for a new text. A text equal to the stored one after stripping is not a
  change: it skips the length check and keeps the stored text, so an over-long extracted requirement can still be
  excluded or moved while the UI sends its unchanged text. The resulting (category, included) must fit the limit,
  counting the other included requirements (`category_full`). `source`, `quote` and `quote_confirmed` never change.
  When the result equals the stored requirement, it is returned without cancelling or writing anything.
- **Every change stops a running evaluation:** add, update and delete call `await runner.cancel(session.id)` after all
  checks passed and before the write. Workers hold a snapshot of the requirements, so they must not outlive it.
  Ratings already stored stay. The evaluation is not restarted: the user starts it when the edits are done.
- **What a change costs** (the repository applies it in the same transaction, 9.2):

  | Change | Stored ratings | LLM needed |
  |---|---|---|
  | category; exclude; delete; include one that is already rated | kept (deleted with a deleted requirement) | no |
  | text (any difference, also a typo fix: code cannot tell if the meaning changed) | of this requirement deleted | for this requirement |
  | add; include one that was never rated | kept | for this requirement |

### 8.3 Resumes service (`services/resumes_service.py`)

```python
class AddResumeResult(BaseModel, frozen): resume: Resume; duplicate: bool
async def add_resume(repo, session, filename: str, text: str, settings) -> AddResumeResult
async def delete_resume(repo, session, resume_id: int) -> None
```
- `add_resume`: requires a vacancy (`no_vacancy`). `clean_text`, then the checks in section 6 in this order:
  too short, too long, duplicate (returns the existing resume with `duplicate=True`), count limit. Stores the
  cleaned `text`, its sha256 hash, status PENDING.
- `delete_resume`: 409 `resume_processing` when PROCESSING; deletes the resume and its ratings. The runner claims
  resumes without the session lock (8.8), so the repository delete is conditional (9.2): when it reports the resume
  as PROCESSING (claimed after the check), the answer is 409 `resume_processing` too.
- There is no per-resume retry: starting an evaluation takes the FAILED resumes too (8.5).

### 8.4 Resume evaluation (`services/resume_evaluator.py`)

```python
class EvaluationOutcome(FrozenModel):
    ratings: list[RatingDraft]   # every usable rating, in send order (7.3)
    error: str | None            # shown to the recruiter; None when every given requirement has a rating
    rate_limited: bool           # the provider rate limit ended the evaluation; the runner stops the batch (8.5)

async def evaluate_resume(client, requirements: Sequence[Requirement], resume_text: str, settings, sleep=asyncio.sleep) -> EvaluationOutcome
```
`RatingDraft` is defined in 4.1; `repo.save_ratings` attaches the `resume_id`. `LlmError` never leaves this function.
No requirements → `EvaluationOutcome(ratings=[], error=None, rate_limited=False)` without an LLM call.

Uses `settings.evaluation_llm` (7.1). Algorithm (`attempts = 1 + validation_retries`, shared by full and partial
requests):
1. `pending` = all requirement ids; `accepted` = {}; `last_item` = {} (last usable item per id); `problems` = None.
2. While attempts remain and `pending` is not empty: send a request for `pending` only (schema enum = their `R<n>`
   ids, user message with `problems`). Structurally invalid → consume the attempt, keep `pending` and `problems`,
   continue. Otherwise, for each id in `pending`, take the **first** item with that id (later duplicates and unknown
   ids are ignored), store it in `last_item` if its explanation is not empty, and collect every problem that applies (explanation and quote are
   stripped first):
   - no item → `missing` (no other checks)
   - explanation empty or `len > allowed(MAX_EXPLANATION_CHARS)` → `explanation_invalid`
   - rating 1/2 and quote None or empty → `quote_missing`
   - rating 1/2 and `len(quote) > allowed(MAX_QUOTE_CHARS)` → `quote_too_long`
   - rating 1/2, quote not too long, and not `quote_exists(quote, resume_text)` → `quote_not_found`
   - no problems → accepted (rating 0: quote set to None).
   Ids that are not accepted form the next `pending` and `problems`. `last_item` is never cleared: an id
   that is missing or has an empty explanation in a later response keeps the usable item from an earlier one.
   An `LlmError` (after the 7.1 retries) ends the loop; what was collected so far goes to step 3.
3. After the loop, for each still-pending id: no `last_item` → the requirement has no usable rating and is left out of
   `ratings`. The ratings of the other requirements are still returned, so the next evaluation asks only for the
   missing ones (8.5).
4. With a `last_item`, accept it as is (nothing is ever cut): an explanation over
   `allowed(MAX_EXPLANATION_CHARS)` is kept; `evidence_confirmed=False` if the `last_item` has a quote problem
   (`quote_missing`, `quote_too_long`, `quote_not_found`), else True; the quote as returned, None if empty after
   stripping.
5. Items accepted in step 2 get `evidence_confirmed=True`; rating 0 is always True with quote None.

6. `error` is None when every id has a rating, even if an `LlmError` ended the loop. Otherwise: `LlmRateLimitError` →
   `str(error)` (the 7.1 message with the wait); `LlmProviderError` → `f"Provider error: {error}"`; no `LlmError` →
   "The model did not return a valid rating and explanation for every requirement after retries."
7. `rate_limited` is True whenever an `LlmRateLimitError` ended the loop, also when `error` is None.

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
  `evaluate_resume` with the session's included requirements **that have no stored rating for this resume**
  (`repo.list_rated_requirement_ids`); then `repo.save_ratings` with `client.model` when the outcome has ratings, and the
  status: DONE when `outcome.error` is None, else FAILED with that error. The status write never touches the model:
  a cancel between the two writes must not lose it (9.2). A resume with nothing missing becomes DONE without an LLM call.
- **A rate limit stops the batch.** When `outcome.rate_limited`, the resume gets its status as above (FAILED with an
  error that says when to try again, or DONE if every rating is usable), and the task stops claiming: every worker ends after its current resume, the rest stay
  PENDING, and the task ends. Without this rule each worker would claim the next resume, hit the same limit at once,
  and mark every remaining resume FAILED. The user starts evaluation again after the wait; it continues with the
  FAILED and PENDING resumes. The stop flag is set before the results are written. Other failures affect only their own resume.
- **Any other exception** (not cancellation) while processing a resume sets it FAILED
  with the fixed error `"Unexpected error during evaluation."` (the exception text is not shown) and the batch
  continues. If that status write itself raises, the exception propagates and ends the task (the `TaskGroup`
  cancels the other workers, whose resumes go back to PENDING as on cancel). Before the task ends with that error it
  calls `repo.reset_processing(session_id)` (errors of this call are suppressed; the original exception still
  propagates), so the resume is not left PROCESSING until a server restart. This is safe because a session has one
  task at a time and its workers have all stopped.
- Resumes set to PENDING while the task runs (new upload, failed ones queued again) are picked up by running workers.
- **`start` while a task runs** (it may be stopping: workers already got None) records a restart request for the
  session. When the task ends without being cancelled and without a rate-limit stop, and a restart was requested,
  the runner starts a new task for the session at once. A task that stopped for a rate limit drops the request
  (made before or during the stop): restarting would claim more resumes and fail them on the same limit. The
  PENDING resumes wait until the user starts evaluation again. `_run` returns `True` when it stopped for a rate
  limit, else `False`; the done callback reads it only when the task neither was cancelled nor raised. A task
  that raised still honours a restart request. `cancel`/`cancel_all` clear the request.
- Each task first reads the session's included requirements; when there are none (also when the session is gone), the
  task ends without claiming.
- On cancel, a resume left in PROCESSING is set back to PENDING: by its worker, and once more by `cancel`, which calls
  `repo.reset_processing(session_id)` after the task has ended (a worker cancelled during its own status write cannot
  do it, and every requirement edit cancels the evaluation, 8.2). Without a running task `cancel` does nothing.
- App startup: `repo.reset_processing()` (no session id) sets every PROCESSING resume to PENDING.
- **Evaluation start** (`POST evaluation`, inside the session lock): at least one included requirement, else 409
  `no_included_requirements`; then `repo.requeue_failed(session_id)`, then `runner.start`. So one action evaluates
  everything that lacks ratings: new, changed and failed resumes.

### 8.6 Results (`services/results_service.py`)

```python
class RatingView(BaseModel, frozen): requirement_id: int; category: Category; requirement_text: str; rating: int; explanation: str; quote: str | None; evidence_confirmed: bool
class CandidateResult(BaseModel, frozen): resume_id: int; filename: str; model: str; rank: int; group: Group; score: float; counts: dict[Category, CategoryCount]; unconfirmed_count: int; ratings: list[RatingView]
class PendingCandidate(BaseModel, frozen): resume_id: int; filename: str; status: ResumeStatus; error: str | None
class Results(BaseModel, frozen): evaluated: list[CandidateResult]; not_evaluated: list[PendingCandidate]

async def build_results(repo, session) -> Results
```
- `evaluated`: DONE resumes. Score, group and counts are computed at read time from the stored ratings and the
  current included requirements (4.3); ratings of excluded requirements stay stored and are left out. Sorted by `ranking_key`; `rank` is 1-based. `score` rounded to 2 decimals
  **after** sorting. `ratings` ordered like the LLM ids (7.3).
- `model` of a candidate is the model stored on its resume by the latest evaluation that gave ratings (8.5), not the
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
  requirements extract/add/patch/delete, resumes add/delete, `POST evaluation`. So a check and the
  write it guards never interleave with another change of the same session (an edit during an extraction, two
  uploads of the same file, edits racing an evaluation start, a vacancy replaced during an extraction).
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
         vacancy_text TEXT)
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
Datetimes are ISO 8601 UTC strings. No migration: a database file created earlier keeps an unused
`requirements_approved` column with a default, which nothing reads or writes.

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
set_vacancy(session_id, text) -> None                    # also: requirements and ratings deleted, resumes kept and reset
replace_requirements(session_id, items: Sequence[NewRequirement]) -> list[Requirement]  # also: ratings deleted (cascade),
                                                         # resumes reset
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
set_resume_status(resume_id, status, error: str | None = None) -> None
claim_next_pending(session_id) -> Resume | None
requeue_failed(session_id) -> int                         # FAILED -> PENDING with error None; returns the count (8.5)
list_rated_requirement_ids(resume_id) -> set[int]
reset_processing(session_id: str | None = None) -> int   # PROCESSING -> PENDING; all sessions when None (8.5)
save_ratings(resume_id, drafts: Sequence[RatingDraft], model: str) -> None   # upsert per requirement; other ratings stay
list_ratings(session_id) -> list[Rating]
read_results_inputs(session_id) -> ResultsInputs          # resumes, requirements, ratings of the session, one transaction
```
`ResultsInputs` is a frozen model in `storage/repository.py`: `resumes: list[Resume]` (by position),
`requirements: list[Requirement]` (by position), `ratings: list[Rating]`.
- **Resumes reset** (`set_vacancy`, `replace_requirements`): every resume of the session gets status PENDING, `error`
  and `model` None. Both callers cancel the runner first, so no resume is PROCESSING.
- `set_resume_status`: `error` is always written (None clears it); the model is not touched.
- `save_ratings`: the ratings and the resume's `model` are written in one transaction, so a rated resume always has one.
- `update_requirement`: when the text differs from the stored one, the ratings of this requirement are deleted.
- **Status refresh:** `add_requirement`, `update_requirement` and `delete_requirement` end with a private
  `_refresh_resume_statuses(session_id)` in the same transaction. A resume is *complete* when the session has at least
  one included requirement and the resume has a rating for each included one. PENDING or FAILED and complete → DONE
  with `error` None; DONE and not complete → PENDING. PROCESSING is never touched; a FAILED resume that is not
  complete keeps its error. The condition, used in both statements:
  ```sql
  EXISTS (SELECT 1 FROM requirements q WHERE q.session_id = resumes.session_id AND q.included = 1)
  AND NOT EXISTS (SELECT 1 FROM requirements q WHERE q.session_id = resumes.session_id AND q.included = 1
      AND NOT EXISTS (SELECT 1 FROM ratings t WHERE t.resume_id = resumes.id AND t.requirement_id = q.id))
  ```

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
`/files`) and uses relative paths (`""`, `"/{id}"`).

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
  type, so `/files/text` has no `try`/`except`.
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
| `requirements_exist` | 409 | "The session already has requirements; confirm re-extraction to replace them." |
| `no_included_requirements` | 409 | "Include at least one requirement before evaluating." |
| `resume_processing` | 409 | "The resume is being evaluated." |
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

`create_app(settings: Settings | None = None, extraction_client: LlmProviderClient | None = None,
evaluation_client: LlmProviderClient | None = None, now=..., sleep=asyncio.sleep) -> FastAPI`. The hourly cleanup (9.3)
waits through `sleep`.
The lifespan opens the DB and builds `Repository`, the two clients (`OpenAiCompatibleClient(settings.extraction_llm)`
and `OpenAiCompatibleClient(settings.evaluation_llm)`, each unless given) and `EvaluationRunner` (with the evaluation
client), stored on `app.state`, plus `SessionLocks` (8.8). `run_extraction` gets the extraction client. `api/dependencies.py` exposes them and `get_active_session`.

| Method & path | Body | Response | Notes |
|---|---|---|---|
| POST `/files/text` | multipart `file` | `{text, char_count, max_chars}` | 5.1, 5.2; reads at most `MAX_FILE_BYTES + 1` bytes of the upload, runs `extract_text` **and** `clean_text` in one `asyncio.to_thread` call (cleaning megabytes on the event loop froze every other request); text_too_short check; not session-bound; saves nothing. Module `routes/files.py`, response model `FileTextOut` |
| POST `/sessions` | – | `{session_id}` 201 | |
| DELETE `/sessions/{id}` | – | 204 | |
| GET `/sessions/{id}` | – | `{session_id, has_vacancy, resume_count, max_resumes}` | |
| PUT `/sessions/{id}/vacancy` | `{text, replace: bool=false}` | `{char_count, changed}` | clean + 6 checks; cleaned text equal to the stored vacancy → 200 `changed=false`, nothing else happens (whatever `replace` is); a different text with an existing vacancy and `replace=false` → `vacancy_exists`; replace cancels the runner, deletes requirements and ratings and keeps the resumes as PENDING (9.2); stored → `changed=true` |
| GET `/sessions/{id}/vacancy` | – | `{text}` | `no_vacancy` if none |
| POST `/sessions/{id}/requirements/extract` | `{replace: bool=false}` (body optional) | `RequirementsOut` | 8.2 `run_extraction`; requirements present and `replace=false` → `requirements_exist` |
| GET `/sessions/{id}/requirements` | – | `RequirementsOut` | |
| POST `/sessions/{id}/requirements` | `{category, text}` | `RequirementOut` 201 | |
| PATCH `/sessions/{id}/requirements/{rid}` | `{text?, category?, included?}` | `RequirementOut` | |
| DELETE `/sessions/{id}/requirements/{rid}` | – | 204 | |
| POST `/sessions/{id}/resumes` | `{filename, text}` | `{resume: ResumeOut, duplicate}` 201 (200 if duplicate) | |
| GET `/sessions/{id}/resumes` | – | `[ResumeOut]` | |
| GET `/sessions/{id}/resumes/{rid}/text` | – | `{text}` | the text sent to the LLM (7.3 only removes delimiter tags) |
| DELETE `/sessions/{id}/resumes/{rid}` | – | 204 | |
| POST `/sessions/{id}/evaluation` | – | 202 | 8.5 "Evaluation start": `no_included_requirements`; failed resumes queued again; `runner.start` |
| GET `/sessions/{id}/evaluation` | – | `{running, pending, processing, done, failed}` | |
| GET `/sessions/{id}/results` | – | `Results` | |
| GET `/sessions/{id}/results.csv` | – | `text/csv`, `Content-Disposition: attachment; filename="results.csv"` | |

**Confirmation of data loss.** The server asks for `replace=true` only where one request can wipe much work by
accident: re-extraction and a changed vacancy. `DELETE` routes and a requirement text change (loses the ratings of
that requirement) do what they say at once; the UI asks before them.

`RequirementOut` = `Requirement` without `session_id`, plus `text_too_long: bool` (`len(text) >
allowed(MAX_REQUIREMENT_CHARS)`, computed at read time). `RequirementsOut = {items: [RequirementOut], limits:
{category: int}}`. `ResumeOut = {id, filename, char_count, status, error}`. All in `api/schemas.py`,
which also builds them from domain objects (routers keep no mapping helpers):
`RequirementOut.from_domain(requirement: Requirement, settings: Settings) -> RequirementOut`,
`RequirementsOut.from_domain(requirements: Sequence[Requirement], settings: Settings) -> RequirementsOut` (`limits = dict(CATEGORY_LIMITS)`), `ResumeOut.from_domain(resume: Resume) -> ResumeOut`
(`char_count = len(resume.text)`); all `classmethod`s.
Every request text field (`VacancyIn.text`, `RequirementIn.text`, `RequirementPatch.text`, `ResumeIn.filename`,
`ResumeIn.text`) has the type `SafeText = Annotated[str, AfterValidator(replace_lone_surrogates)]` (5.2): the JSON
parser accepts escapes like `"\ud800"`, which cannot be stored or sent as UTF-8.

