# PLAN: Resume screening prototype, block `backend`

> **Completed: every session is done and approved.** This file is history, not a source of truth. The current state is in
> [the spec](../../specs/resume-screening-prototype/SPEC.md); sections, texts and names cited here are those of the time of the work and may have changed since.
> What was suggested or deferred along the way is in the [backlog](../../specs/backlog/SPEC.md).

Part of `docs/plans/resume-screening-prototype/PLAN.md`: its "How to execute" rules and session report apply.

## backend

Storage, services, runner and HTTP API. Branch `feat/resume-screening-prototype-backend`.

### Session 1: Database and repository, sessions and requirements
- Goal: SQLite schema and the session and requirement half of `Repository`.
- Files to touch: `src/llm_resume_screening/storage/__init__.py`, `storage/database.py`, `storage/repository.py`,
  `tests/unit/llm_resume_screening/storage/database_test.py`,
  `tests/unit/llm_resume_screening/storage/repository_test.py`, `tests/integration/repository_sqlite_test.py`,
  `tests/integration/conftest.py`.
- Steps: SPEC §9.1; repository methods from `create_session` to `delete_requirement` (SPEC §9.2) and
  `NewRequirement`.
- Tests to write first (red):
  - unit: row ↔ model conversion helpers (bools, enums, datetimes round-trip) and position calculation, with the
    connection mocked via `mocker.patch.object`/`AsyncMock` only where no SQL behavior is involved;
  - integration (real SQLite file in `tmp_path`, fixture in `tests/integration/conftest.py`): tables created
    twice without error; foreign keys on (deleting a session cascades); create/get/touch (injected `now`);
    `delete_expired_sessions` at the TTL boundary (exactly TTL kept, TTL + 1 s deleted); `set_vacancy` clears
    requirements and resumes and the approved flag; replace/add/list/update/delete requirements; positions are
    max + 1 and not compacted; `get_requirement` of another session → None.
- Acceptance criteria: every method commits; datetimes stored as ISO UTC.
- Out of scope: resumes and ratings methods.
- Commit: `feature(storage): add sqlite schema and session repository`
- [x] Done
- [x] Approved

### Session 2: Repository, resumes and ratings
- Goal: the rest of `Repository`.
- Files to touch: `storage/repository.py`, its unit test, `tests/integration/repository_sqlite_test.py`.
- Steps: methods from `add_resume` to `list_ratings` (SPEC §9.2) and `NewResume`.
- Tests to write first (red), integration unless pure conversion:
  - add/get/list/count/delete resumes; `find_resume_by_hash`; the UNIQUE(session, hash) constraint;
  - `set_resume_status` with and without error/model;
  - `claim_next_pending` returns the lowest position, sets PROCESSING, returns None when none; two concurrent
    claims (`asyncio.gather`) never return the same resume;
  - `reset_processing` counts and resets only PROCESSING;
  - `save_ratings` replaces existing ratings; deleting a resume or requirement cascades to ratings;
  - `list_ratings` only for the given session.
- Acceptance criteria: `claim_next_pending` is atomic (single UPDATE … RETURNING or a transaction).
- Out of scope: services.
- Commit: `feature(storage): add resume and rating repository methods`
- [x] Done
- [x] Approved

### Session 3: Requirements and resumes services
- Goal: SPEC §8.2 and §8.3, and `AppError` (SPEC §10) used by services.
- Files to touch: `src/llm_resume_screening/api/__init__.py`, `api/errors.py` (`AppError` and the handler),
  `services/requirements_service.py`, `services/resumes_service.py`, `tests/unit/mocks.py` (an autospec
  `Repository` mock helper), their unit tests under `tests/unit/llm_resume_screening/…`.
- Steps: implement as specified; services raise `AppError` with the SPEC codes and statuses.
- Tests to write first (red), repository mocked:
  - `run_extraction`: no vacancy; locked; category limits mark overflow `included=False` per category in LLM order;
    `source=LLM`;
  - `add_requirement`: text stripped; empty and `allowed_chars(MAX_REQUIREMENT_CHARS, LENGTH_TOLERANCE_PERCENT) + 1`
    → `invalid_requirement`; exactly the allowed length accepted; a length between the base limit and the allowed
    one accepted; category full; locked;
  - `update_requirement`: not found; moving into a full category; including into a full category; excluding is
    always allowed; source/quote unchanged; locked;
  - `delete_requirement`: not found; locked;
  - `approve_requirements`: no included → `no_included_requirements`; an included text over the allowed length
    (from extraction) does **not** block and approval succeeds; already approved → `requirements_locked`;
  - `run_extraction`: an extracted item with `quote=None` is stored with `quote=None`, `quote_confirmed=False`;
  - `add_resume`: no vacancy; check order (short before long before duplicate before limit); duplicate returns
    existing; limit at `MAX_RESUMES_PER_SESSION`; text stored cleaned with sha256;
  - `delete_resume`: processing → `resume_processing`; not found;
  - `retry_resume`: only FAILED; clears error.
  - `api/errors.py` handler returns the SPEC body shape; `headers` given → set on the response; `headers=None` →
    no extra headers.
- Acceptance criteria: every error code from SPEC §8.2–8.3 has a test.
- Out of scope: routes.
- Commit: `feature(services): add requirements and resumes services`
- [x] Done
- [x] Approved

### Session 4: Evaluation runner
- Goal: `EvaluationRunner` per SPEC §8.5.
- Files to touch: `services/evaluation_runner.py`,
  `tests/unit/llm_resume_screening/services/evaluation_runner_test.py`,
  `tests/integration/evaluation_runner_repository_test.py`.
- Tests to write first (red):
  - unit (repo mocked, `evaluate_resume` patched): `start` twice → one task; worker stops on None; success saves
    ratings and sets DONE with the (evaluation) client model; `EvaluationFailedError` sets FAILED with the message;
    concurrency equals `EVALUATION_LLM_MAX_CONCURRENCY` (count overlapping calls with an `asyncio.Event`); `cancel` resets a
    PROCESSING resume to PENDING; `is_running` true while running and false after; `wait` without a task returns;
    `EvaluationRateLimitedError` on one resume (concurrency 1, 3 PENDING) → that resume FAILED with the error's
    message, no further `claim_next_pending` call, the other two stay PENDING and the task ends; with concurrency 2
    the other worker finishes its current resume (DONE) and claims nothing more; a plain `EvaluationFailedError`
    does not stop the batch.
  - integration (real Repository, FakeLlmClient): 3 resumes all reach DONE with stored ratings; a resume added
    while running is evaluated; one failing resume does not stop the others; a rate-limited resume
    (`LlmRateLimitError(12.0)` from the client after the retries) stops the batch, its error is
    `"Rate limit reached. Try again in 12 s."`, and a later `start` evaluates the PENDING rest.
- Acceptance criteria: no real sleeps; tasks cleaned up after completion.
- Out of scope: routes.
- Commit: `feature(evaluation): add async evaluation runner`
- [x] Done
- [x] Approved

### Session 5: Results and CSV export
- Goal: SPEC §8.6 and §8.7.
- Files to touch: `services/results_service.py`, `services/csv_export.py`, their unit tests.
- Tests to write first (red):
  - results: ranking by group then score then position; rank 1-based; score rounded to 2 decimals after sorting
    (two scores 70.004 and 70.006 keep their order); counts and `unconfirmed_count`; ratings ordered like the LLM
    ids; not-evaluated list by position includes PENDING, PROCESSING and FAILED with errors; no DONE resumes →
    empty `evaluated`; requirements excluded after rating are ignored.
  - CSV: exact header; one row per rating; not-evaluated rows with empty columns; `yes`/`no`; quotes with commas,
    newlines and Cyrillic round-trip through `csv.reader`; `\r\n` line ends.
- Acceptance criteria: matches SPEC §8.6–8.7.
- Out of scope: routes.
- Commit: `feature(results): add ranked results and csv export`
- [x] Done
- [x] Approved

### Session 6: API app, sessions, extract and vacancy routes
- Goal: `create_app` with lifespan, dependencies, and the first route groups.
- Files to touch: `api/app.py`, `api/dependencies.py`, `api/schemas.py`, `api/routes/__init__.py`,
  `api/routes/sessions.py`, `api/routes/extract.py`, `api/routes/vacancy.py`, unit tests for each.
- Steps: SPEC §9.3 and §10 for `/extract`, `/sessions…`, `/vacancy`. Route unit tests build the app with
  `create_app(SettingsFactory.build(), extraction_client=FakeLlmClient([]), evaluation_client=FakeLlmClient([]))`,
  replace dependencies through
  `app.dependency_overrides` with autospec mocks from `tests/unit/mocks.py`, and call it through
  `httpx.AsyncClient(transport=httpx.ASGITransport(app))` (lifespan not run).
- Tests to write first (red):
  - lifespan (unit, `connect` and `Repository` patched): runs `delete_expired_sessions` and `reset_processing` on
    startup; the hourly cleanup task is cancelled on shutdown; without injected clients it builds two
    `OpenAiCompatibleClient`s from `settings.extraction_llm` and `settings.evaluation_llm` (patched constructor,
    assert both profiles); the runner gets the evaluation client;
  - `get_active_session`: missing → 404; expired → deleted and 404; active → touched;
  - `/extract`: each extraction error → its status/code; short text → `text_too_short`; over-limit text returned
    with `char_count > max_chars`; nothing stored;
  - sessions: create 201; get; delete 204 cancels the runner;
  - vacancy: put with cleaning and checks; existing + `replace=false` → `vacancy_exists`; `replace=true` cancels
    the runner and replaces; get with no vacancy → `no_vacancy`.
- Acceptance criteria: error body shape per SPEC §10.
- Out of scope: other routes.
- Commit: `feature(api): add app, session, extract and vacancy routes`
- [x] Done
- [x] Approved

### Session 7: Remaining routes and the API flow test
- Goal: requirements, resumes, evaluation and results routes; the full-flow integration test.
- Files to touch: `api/routes/requirements.py`, `api/routes/resumes.py`, `api/routes/evaluation.py`,
  `api/routes/results.py`, `api/schemas.py`, `api/app.py`, unit tests, `tests/integration/api_services_test.py`.
- Tests to write first (red):
  - unit per route: success status and body; each service `AppError` passes through; `ExtractionFailedError` and
    `LlmProviderError` → 502 `llm_failed`; `LlmRateLimitError` → 503 `llm_rate_limited` with `str(error)` as the
    message, and `Retry-After: 8` for `LlmRateLimitError(7.2)` / no `Retry-After` for `LlmRateLimitError(None)`;
    `LlmTransientError` (after retries) → 502 `llm_failed`; `text_too_long` flag in
    `RequirementOut` (false at exactly `allowed_chars(MAX_REQUIREMENT_CHARS, LENGTH_TOLERANCE_PERCENT)`, true one
    char over); duplicate resume → 200 vs 201; retry starts the runner; evaluation start requires approval;
    evaluation status counts; CSV content type, disposition and `utf-8-sig` BOM.
  - integration (SPEC §13): real SQLite in `tmp_path`, two FakeLlmClients (`extraction_client` with scripted
    extraction responses, `evaluation_client` with scripted rating responses; assert each received only its own
    requests); the lifespan is entered manually with `app.router.lifespan_context(app)` (no extra dependency); flow vacancy → extract →
    edit → approve → 2 resumes (+1 duplicate) → evaluate → `runner.wait` → results ranking → CSV rows.
- Acceptance criteria: every endpoint in SPEC §10 exists with the listed method, path and status.
- Out of scope: UI.
- Commit: `feature(api): add requirements, resumes, evaluation and results routes`
- [x] Done
- [x] Approved

### Session 8: Block review follow-ups: repository lock, unexpected runner errors, shutdown, lifespan test
- Goal: the four end-of-block review fixes. SPEC §8.5 (`cancel_all`, any other exception), §9.2 (one transaction
  per public method under an `asyncio.Lock`, rollback on error), §9.3 (shutdown order), §13 (`app_lifespan_test.py`).
- Files to touch: `storage/repository.py`, `services/evaluation_runner.py`, `api/app.py`, their unit tests
  (`tests/unit/llm_resume_screening/storage/repository_test.py`, `services/evaluation_runner_test.py`,
  `api/app_test.py`), `tests/unit/mocks.py` (only if the fake connection helper needs `rollback`),
  `tests/integration/repository_sqlite_test.py`, `tests/integration/app_lifespan_test.py` (new),
  `tests/integration/conftest.py` (only for a shared fixture).
- Steps:
  1. `Repository`: add `self._lock = asyncio.Lock()` and one private async context manager `_transaction()` that
     holds the lock, yields, commits on success, and on any exception rolls back and re-raises. Every public method
     runs its statements inside it and no longer calls `commit` itself (read-only methods also use it, so a read
     never sees another method's uncommitted half). Private helpers (`_query`, `_execute`, `_insert_requirement`)
     do not take the lock.
  2. `EvaluationRunner`: `cancel_all()` cancels every task in the dict and awaits them all (suppressing
     `CancelledError`); in `_process`, after `except EvaluationFailedError`, add `except Exception` → FAILED with
     the module constant `UNEXPECTED_ERROR_MESSAGE = "Unexpected error during evaluation."`, the batch continues.
     `except asyncio.CancelledError` keeps working (it is not an `Exception`).
  3. Lifespan `finally`: cancel and await the cleanup task, then `await app.state.runner.cancel_all()`, then close
     the connection.
- Tests to write first (red):
  - unit, repository (mocked connection): a method that raises mid-way calls `rollback` and not `commit`, and
    re-raises; a successful method commits once; two methods started with `asyncio.gather` run one after the other
    (the second starts its statements only after the first committed; record the call order on the fake
    connection); parametrize over a few methods rather than copying tests.
  - integration, repository (real SQLite): `save_ratings` with a draft whose `requirement_id` does not exist
    (foreign key violation) → raises, and the resume's previous ratings are still there after a following
    successful call of another method (proves the rollback: the old DELETE was not committed by someone else);
    `asyncio.gather` of `set_vacancy` and `add_requirement` on the same session completes (no deadlock) and leaves
    a consistent state.
  - unit, runner: an unexpected `RuntimeError` from `evaluate_resume` → that resume FAILED with
    `UNEXPECTED_ERROR_MESSAGE` (not the exception text), the next resume is still evaluated (DONE); `cancel_all`
    with tasks for two sessions cancels both, resets their PROCESSING resumes to PENDING and leaves the dict empty;
    `cancel_all` with no tasks returns.
  - unit, lifespan: on shutdown `runner.cancel_all` is awaited after the cleanup task is cancelled and before
    `conn.close` (record the order with a shared `mocker.Mock` parent or a call list).
  - integration, `app_lifespan_test.py` (real SQLite in `tmp_path`, FakeLlmClients, settable clock, lifespan entered
    with `app.router.lifespan_context(app)`):
    - cleanup: an injected `sleep` that returns at once the first time and then blocks on an `asyncio.Event`;
      before entering, store an expired session (clock moved back) and a fresh one; after the loop's first pass
      the expired session is gone and the fresh one remains;
    - shutdown: an approved session with one resume, the evaluation client blocks inside its call (e.g. a fake
      whose call awaits an event that is never set), start the runner, wait until the resume is PROCESSING, leave
      the lifespan; reopen the database with `connect` + `Repository` and assert the resume is PENDING.
    Bound every event/task wait with `asyncio.wait_for`.
- Acceptance criteria: no public `Repository` method calls `commit` outside `_transaction()`; unit coverage 100%;
  integration coverage ≥95%; no test waits without a timeout.
- Out of scope: separate connections, logging (SPEC 1.2 item 13).
- Commit: `fix(backend): add repository lock, unexpected runner errors and shutdown cancel`
- [x] Done
- [x] Approved

### Session 9: Re-extraction after approval and unchanged vacancy
- Goal: SPEC §8.2 (`run_extraction` with `runner` and `replace`, new code `requirements_approved`, manual edits stay
  locked), §9.2 (`replace_requirements` also resets resumes and the approval), §10 (`PUT /vacancy` answers
  `{char_count, changed}` and is a no-op for the same text; `POST /requirements/extract` takes `{replace}`).
- Files to touch: `services/requirements_service.py`, `storage/repository.py`, `api/routes/requirements.py`,
  `api/routes/vacancy.py`, `api/schemas.py`, their unit tests, `tests/integration/repository_sqlite_test.py`,
  `tests/integration/api_services_test.py`.
- Steps:
  1. `Repository.replace_requirements`: inside its one transaction, also `UPDATE resumes SET status=PENDING,
     error=NULL, model=NULL WHERE session_id=?` and `UPDATE sessions SET requirements_approved=0 WHERE id=?`
     (ratings go by the existing cascade when the old requirements are deleted).
  2. `run_extraction(repo, client, runner, session, settings, *, replace=False, sleep=asyncio.sleep)`: `no_vacancy`;
     approved and not `replace` → `AppError(409, "requirements_approved", ...)`; then extract (LLM), then
     `await runner.cancel(session.id)`, then `replace_requirements`. Remove the `requirements_locked` check from it
     only; add/update/delete/approve keep it.
  3. Route `POST /requirements/extract`: optional JSON body `ExtractRequest {replace: bool = False}` (a missing body
     means `replace=False`), passes `runner`.
  4. Route `PUT /vacancy`: after cleaning and the length checks, if the session's vacancy equals the cleaned text →
     `VacancyOut(char_count, changed=False)` with no repository write and no runner call; otherwise the existing
     logic, answering `changed=True`. Rename the response schema to `VacancyOut {char_count, changed}` (one schema,
     no duplicate).
  5. Remove code that only served the old rule (no dead branches, no unused error paths); keep names role-based.
- Tests to write first (red):
  - unit, service: approved + `replace=False` → `requirements_approved`, the extractor and the runner not called;
    approved + `replace=True` → extractor, then `runner.cancel`, then `replace_requirements`, in that order (record
    the order); not approved ignores `replace` (both values work); an extraction error → `runner.cancel` and
    `replace_requirements` not called; `no_vacancy` still first; add/update/delete/approve still raise
    `requirements_locked` when approved (keep the existing tests).
  - unit, routes: extract with no body, `{}`, `{"replace": true}`; `requirements_approved` → 409 body; vacancy same
    text with `replace` false and true → 200 `changed=false`, no `set_vacancy`, no runner cancel; same text after
    cleaning (extra spaces/newlines that `clean_text` removes) counts as the same; different text → `changed=true`;
    the old `vacancy_exists` / replace tests still pass.
  - integration, repository: after `save_ratings` and statuses DONE/FAILED/PENDING and approval,
    `replace_requirements` leaves no ratings, every resume PENDING with error and model None, and approved False;
    another session is untouched.
  - integration, API flow (`api_services_test.py`): after the full flow (results present), extract with no body →
    409 `requirements_approved`; with `replace=true` → new requirements, `GET /results` has no evaluated candidates
    and all resumes are not evaluated/PENDING, the session is not approved; approve and evaluate again → results
    ranked again; `PUT /vacancy` with the same text → `changed=false` and requirements/resumes kept.
- Acceptance criteria: unit coverage 100%, integration ≥95%; no leftover code for the old "extraction locked" rule.
- Out of scope: UI (block `ui`), editing approved requirements, the rating cache.
- Commit: `feature(requirements): allow confirmed re-extraction and unchanged vacancy saves`
- [x] Done
- [x] Approved

### Session 10: Concurrency: session lock, conditional delete, runner restart, one-read results
- Goal: the race findings of both code reviews. SPEC §8.8 (`SessionLocks`), §8.3 (conditional delete), §8.5 (restart
  request, approval check at task start), §8.6 (one read via `read_results_inputs`), §9.2 (`delete_resume -> bool`,
  `read_results_inputs`, `ResultsInputs`), §10 (`SessionLocks` on `app.state`).
- Files to touch: `services/session_locks.py` (new), `api/app.py`, `api/dependencies.py` (`get_session_locks`), the
  mutating routes in `api/routes/sessions.py`, `vacancy.py`, `requirements.py`, `resumes.py`, `evaluation.py`,
  `services/resumes_service.py`, `services/evaluation_runner.py`, `services/results_service.py`,
  `storage/repository.py`, their unit tests, `tests/unit/mocks.py` (autospec helper for `SessionLocks` if routes need
  it), `tests/integration/repository_sqlite_test.py`, `tests/integration/evaluation_runner_repository_test.py`,
  `tests/integration/api_services_test.py`.
- Steps:
  1. `SessionLocks.hold(repo, session_id)`: an `asynccontextmanager`; lock from a `WeakValueDictionary` (create on
     miss), acquire, `repo.get_session` → None raises `AppError(404, "session_not_found", ...)` (reuse the message
     `get_active_session` uses; one constant), yield the fresh session.
  2. Each mutating route keeps `get_active_session` (TTL and touch) and calls its service inside
     `async with locks.hold(repo, session.id) as fresh:` passing `fresh`. Keep the routes thin; no lock logic in
     services.
  3. `Repository.delete_resume` → `DELETE ... WHERE session_id=? AND id=? AND status != PROCESSING`, returns
     `rowcount > 0`. `resumes_service.delete_resume` raises `resume_processing` when it returns False.
  4. `Repository.read_results_inputs` in one `_transaction()`; `build_results` uses it instead of three calls.
  5. Runner: a set of session ids with a restart request; `start` adds to it when a task runs; the done callback
     removes the task and, if the task was not cancelled and a restart is requested, discards the request and starts
     again; `cancel`/`cancel_all` discard requests. `_run` first does `repo.get_session`; None or not approved →
     return.
- Tests to write first (red), each reproducing a finding:
  - unit, `SessionLocks`: two holders of the same id run one after the other (record order); different ids do not
    block each other; a deleted session → 404; the yielded session is the fresh one from the repository; the lock is
    released after an exception inside; the dictionary drops the lock after use (weak).
  - integration, API (`api_services_test.py`, real SQLite, `asyncio.gather` of real requests; make the extraction
    client wait on an `asyncio.Event` so the race window is deterministic; bound waits with `wait_for`):
    approve during an extraction → the extraction finishes first and the approve then sees the new, unapproved
    requirements, no ratings lost, no 500 from results; two concurrent uploads of the same text → one 201 and one
    200 duplicate, no 500; concurrent uploads at the resume limit never exceed it; double retry → one succeeds, one
    409 `invalid_state`, the resume evaluated once; concurrent delete/exclude and approve → never approved with zero
    included; vacancy replaced during an extraction → the requirements belong to the new vacancy flow (the
    extraction ran first, then the replace cleared them).
  - unit + integration, delete: a resume claimed between the check and the delete → 409 `resume_processing` and the
    resume still exists.
  - unit, runner: `start` while the task is ending (workers got None) → a new task runs and evaluates the resume set
    PENDING meanwhile; `start` during a rate-limit stop → evaluation continues after the stop; `cancel` clears a
    restart request (no new task); a task for an unapproved or deleted session claims nothing.
  - integration, runner: a resume retried while the last worker is exiting gets evaluated (not left PENDING).
  - unit + integration, results: `build_results` calls `read_results_inputs` once; a re-extraction committed between
    reads can no longer produce a DONE resume without ratings (results 200).
- Acceptance criteria: every mutating route from SPEC §8.8 runs inside `hold`; unit coverage 100%, integration ≥95%;
  no test waits without a timeout.
- Commit: `fix(backend): serialize session changes and close evaluation races`
- [x] Done
- [x] Approved

### Session 11: Lifecycle and file handling hardening
- Goal: SPEC §9.3 (resilient cleanup loop, `try`/`finally` after `connect`), §10 `/extract` (bounded read,
  `asyncio.to_thread`), §5.1 (any parser exception → `UnreadableFileError`).
- Files to touch: `api/app.py`, `api/routes/extract.py`, `text/extraction.py`, their unit tests,
  `tests/integration/app_lifespan_test.py`, `tests/integration/extraction_parsers_test.py`.
- Steps: the cleanup loop catches `Exception` around one pass and continues; the lifespan wraps everything after
  `connect` in `try`/`finally` (cancel what was started, close the connection); `/extract` reads
  `await file.read(settings.max_file_bytes + 1)` and calls `await asyncio.to_thread(extract_text, ...)`;
  `_read_pdf`/`_read_docx` catch `Exception` (keep the specific `UnreadableFileError` for encrypted PDFs).
- Tests to write first (red):
  - unit, lifespan: a pass that raises → the next pass runs, and shutdown completes without raising; a startup step
    that raises (e.g. `reset_processing`) → the connection is closed and the error propagates.
  - integration, lifespan: a failing startup on real SQLite closes the connection (no hang; bounded with `wait_for`).
  - unit, `/extract`: an upload larger than the limit is read with `max_file_bytes + 1` (assert the read size) and
    gives 413; `extract_text` runs via `asyncio.to_thread` (patch it and assert the call).
  - unit + integration, extraction: a DOCX zip whose `word/document.xml` is not well-formed XML → 422
    `unreadable_file` (it was 500); a PDF whose parser raises a non-`PyPdfError` exception (patched) → 422; the
    existing BadZipFile/encrypted cases keep passing.
- Acceptance criteria: unit coverage 100%, integration ≥95%.
- Commit: `fix(backend): harden lifespan, cleanup loop and file extraction`
- [x] Done
- [x] Approved

### Session 12: Correct output: extraction error text, per-candidate model, CSV formula escaping
- Goal: SPEC §8.1 (fixed `ExtractionFailedError` message), §8.6 (`CandidateResult.model`, no `Results.model`,
  `build_results(repo, session)`), §8.7 (model column per row, formula escaping).
- Files to touch: `services/requirements_extractor.py`, `services/results_service.py`, `services/csv_export.py`,
  `api/routes/results.py`, `api/dependencies.py` (remove `get_evaluation_client` if nothing else uses it), their
  unit tests, `tests/integration/api_services_test.py`, `tests/integration/requirements_extractor_llm_test.py`.
- Tests to write first (red):
  - unit, extractor: `ExtractionFailedError` carries the SPEC message; route test: the 502 body message is that text
    (it was empty).
  - unit, results: two DONE resumes rated by different models → each candidate shows its own model; the configured
    client model is not used (the route no longer depends on the evaluation client).
  - unit, CSV: the model column comes from each candidate; cells starting with `=`, `+`, `-`, `@`, tab, `\r` in
    filename, requirement, explanation, quote, error and model get a leading `'`; ordinary text and numbers are
    unchanged; JSON results keep the raw text.
  - integration, API: an extraction that exhausts its attempts → 502 with the SPEC message; evaluate, switch the
    evaluation client's model, evaluate a new resume → results and CSV show both models per candidate.
- Acceptance criteria: unit coverage 100%, integration ≥95%; no dead code left (`Results.model`, unused client
  dependency).
- Commit: `fix(results): per-candidate model, csv formula escaping and extraction error text`
- [x] Done
- [x] Approved

### Session 13: Runner and storage: rate-limit restart, stuck PROCESSING, failed connect
- Goal: findings 1–3 of the third code review. SPEC §8.5 (a rate-limit stop drops the restart request; reset of the
  session's PROCESSING resumes when the task raises), §9.1 (`connect` closes the connection when a later step
  fails), §9.2 (`reset_processing(session_id=None)`).
- Files to touch: `services/evaluation_runner.py`, `storage/repository.py`, `storage/database.py`, their unit tests
  (`tests/unit/llm_resume_screening/services/evaluation_runner_test.py`,
  `tests/unit/llm_resume_screening/storage/repository_test.py`, `tests/unit/llm_resume_screening/storage/database_test.py`),
  `tests/integration/evaluation_runner_repository_test.py`, `tests/integration/repository_sqlite_test.py`,
  `tests/integration/app_lifespan_test.py` (only if the startup call needs updating).
- Steps:
  1. `Repository.reset_processing(self, session_id: str | None = None) -> int`: without an id, the current query;
     with an id, add `AND session_id = ?`. The startup call in `api/app.py` stays `reset_processing()`.
  2. Runner: `_run(self, session_id) -> bool` returns `stop.is_set()` after the `TaskGroup` (False on the early
     return for a missing or unapproved session). Wrap the `TaskGroup` in `try`/`except Exception:` →
     `with contextlib.suppress(Exception): await self._repo.reset_processing(session_id)`, then `raise`. `except
     Exception` also catches the `ExceptionGroup` of the `TaskGroup`; `CancelledError` is not an `Exception` and is
     unaffected.
  3. `_on_done`: `stopped_by_rate_limit = not task.cancelled() and task.exception() is None and task.result()`;
     restart only when requested, not cancelled and not `stopped_by_rate_limit`. Always discard the request.
  4. `connect`: after `aiosqlite.connect`, wrap the remaining steps in `try`/`except BaseException:` →
     `with contextlib.suppress(Exception): await conn.close()`, then `raise`.
- Tests to write first (red), each reproducing a finding:
  - unit, runner: a restart request made **before** a rate limit (double start while the batch runs) → after the
    429 stop no new task starts and the remaining resumes stay PENDING (no extra FAILED). A restart request made
    **during** the stop → same. This **replaces** `test_start_during_a_rate_limit_stop_continues_after_the_stop`
    (Session 10): the requirement changed in SPEC §8.5; rename it to describe the new rule and assert the new
    outcome; say so in the report. A restart request with a normal end still restarts (existing tests keep
    passing). A task that raised still restarts when requested.
  - unit, runner: when `set_resume_status` raises inside the unexpected-error path, the task ends with the error and
    `reset_processing` was awaited with the session id; when that `reset_processing` raises too, the original
    exception still propagates (from `wait`).
  - unit, repository: `reset_processing(session_id)` builds the session-scoped query; `reset_processing()` the
    global one.
  - integration, repository (real SQLite): two sessions with PROCESSING resumes; `reset_processing(a)` resets only
    session a and returns its count; `reset_processing()` resets both.
  - integration, runner + repository: a resume whose status write fails once (patch `Repository.set_resume_status`
    with `mocker.patch.object` to raise on the first FAILED write) → after the task ends the resume is PENDING, and
    a new `start` evaluates it (Retry/Delete no longer see 409). Rate-limit case: two resumes started twice, the
    first call 429 → the second resume stays PENDING and the runner is not running after `wait`.
  - unit, database: a step after open that raises (patch the connection's `execute`/`executescript`) → `close` was
    awaited and the original exception propagates; a failing `close` does not hide the original exception.
  - integration, database: `connect` on a file holding non-SQLite bytes raises `sqlite3.DatabaseError` within a
    `wait_for` bound, and no new non-daemon thread is left alive (`threading.enumerate()` before/after).
- Acceptance criteria: unit coverage 100%, integration ≥95%; no test waits without a timeout.
- Commit: `fix(backend): stop restarts after rate limits, recover failed status writes and close failed connects`
- [x] Done
- [x] Approved

### Session 14: Requirements: empty extraction, unchanged over-long text
- Goal: findings 4–5. SPEC §8.1 (zero items in total is structurally invalid; none left after dropping empty
  texts → `ExtractionFailedError`), §8.2 (`update_requirement` treats an unchanged text as no change).
- Files to touch: `services/requirements_extractor.py`, `services/requirements_service.py`, their unit tests
  (`requirements_extractor_test.py`, `requirements_service_test.py`, `api/routes/requirements_test.py` if a route
  test is needed), `tests/integration/requirements_extractor_llm_test.py`, `tests/integration/api_services_test.py`.
- Steps:
  1. Extractor: after a response parses, an `ExtractionResponse` whose three arrays are all empty is handled exactly
     like a schema error (consumes the attempt, the loop continues). After step 4 (dropping empty texts), an empty
     list → `raise ExtractionFailedError(EXTRACTION_FAILED_MESSAGE)`.
  2. `update_requirement`: when `text is not None and text.strip() == current.text`, keep `current.text` without the
     length check; otherwise as today (`_clean_requirement_text`).
- Tests to write first (red):
  - unit, extractor: all three arrays empty on every attempt → `ExtractionFailedError` with the SPEC message after
    `attempts` calls. This **replaces** `test_zero_items_is_valid`: the requirement changed in SPEC §8.1; say so in
    the report. Empty first response, valid second → the second result is returned (one attempt consumed). Every
    item with an empty text and no attempts left to repair → `ExtractionFailedError`. `test_an_empty_array_is_fine`
    (one empty category) keeps passing.
  - unit, service: an over-long extracted requirement updated with its unchanged text (also with surrounding
    spaces) and `included=False` → succeeds, text unchanged; with a changed over-long text → 422
    `invalid_requirement` (existing behaviour kept); with an unchanged text and a category change → succeeds.
  - integration, API: approved requirements and DONE resumes, `POST /extract` (re-extraction, `replace=True`) whose
    model returns three empty arrays on every attempt → 502 with the SPEC message, requirements, approval and
    ratings unchanged; PATCH of an over-long requirement with its unchanged text and `included=false` → 200.
- Acceptance criteria: unit coverage 100%, integration ≥95%.
- Commit: `fix(requirements): reject empty extractions and allow unchanged over-long texts`
- [x] Done
- [x] Approved

### Session 15: Input handling: lone surrogates, unpacking limits for PDF and DOCX
- Goal: findings 6–7. SPEC §5.2 (`replace_lone_surrogates`, step 0 of `clean_text`), §10 (`SafeText` request
  fields), §5.1 (unpacking limit `max_bytes` for PDF and DOCX → FileTooLargeError), §6 (limits table).
- Files to touch: `text/cleaning.py`, `text/extraction.py`, `api/schemas.py`, their unit tests
  (`text/cleaning_test.py`, `text/extraction_test.py`, new `api/schemas_test.py` for the `SafeText` fields), the
  route tests named below, `tests/integration/extraction_parsers_test.py`,
  `tests/integration/extraction_cleaning_test.py`, `tests/integration/api_services_test.py`.
- Steps:
  1. `replace_lone_surrogates`: `re.sub("[\ud800-\udfff]", "\ufffd", text)` (compiled pattern constant);
     `clean_text` calls it first.
  2. `api/schemas.py`: `SafeText = Annotated[str, AfterValidator(replace_lone_surrogates)]`; use it for
     `VacancyIn.text`, `RequirementIn.text`, `RequirementPatch.text` (`SafeText | None`), `ResumeIn.filename`,
     `ResumeIn.text`.
  3. `extract_text` passes `max_bytes` to `_read_pdf` and `_read_docx`.
  4. `_read_docx`: open `zipfile.ZipFile(BytesIO(data))` and sum `info.file_size`; over `max_bytes` →
     `FileTooLargeError("The DOCX file is too large when unpacked.")`. Raise it outside the generic `except
     Exception` (or re-raise it) so it is not turned into UnreadableFileError. A non-zip file keeps failing as
     UnreadableFileError.
  5. `_read_pdf`: a module constant listing the pypdf limit field names (`maximum_declared_stream_length`,
     `array_based_stream_maximum_output_length` and every `*_maximum_output_length` field of
     `pypdf.Configuration` in the installed version; confirm the names against the installed pypdf and the
     Context7 docs). Run the reader inside `with pypdf.apply_configuration(**{name: max_bytes for name in ...}):`.
     `LimitReachedError` → `FileTooLargeError("The PDF file is too large when unpacked.")`. Extract page by page;
     when the collected length (characters, including the `"\n"` joins) exceeds `max_bytes` → the same
     FileTooLargeError. Keep the encrypted check and the generic `Exception` → UnreadableFileError for everything
     else.
- Tests to write first (red):
  - unit, cleaning: `replace_lone_surrogates` on a lone high, a lone low, a reversed pair and plain text
    (parametrized); `clean_text` on text with a lone surrogate returns U+FFFD; idempotence still holds.
  - unit, API: `PUT /vacancy`, `POST` requirement, `PATCH` requirement and `POST` resume with a raw JSON body
    containing `"\ud800"` (send `content=` with the escape, not `json=`) → not 500 (the field reaches the service
    with U+FFFD). Parametrize over the routes and fields.
  - unit, extraction: DOCX whose declared uncompressed total is over `max_bytes` (a real small zip of repetitive
    bytes, built in the test) → FileTooLargeError, `code == "file_too_large"`; a DOCX under the limit is parsed as
    before. PDF: `LimitReachedError` from the reader (patched) → FileTooLargeError; pages whose combined text
    exceeds `max_bytes` (patched pages) → FileTooLargeError and later pages are not read; the active pypdf
    configuration inside the reader call has every listed limit equal to `max_bytes` (assert via
    `pypdf.get_configuration()` from a patched `PdfReader`).
  - integration, extraction: a real compressed DOCX of about 1 KB that unpacks over a small `max_bytes` → 413 via
    `/extract` (`api_services_test.py`) and FileTooLargeError from `extract_text`; a real PDF with a FlateDecode
    content stream larger than a small `max_bytes` (build it with pypdf in the test) → FileTooLargeError.
  - integration, API: `PUT /vacancy` with a lone surrogate on real SQLite → 200 and the stored text contains
    U+FFFD; `/extract` with a text file that decodes to a lone surrogate is not possible (UTF-8 decoding rejects
    it), so cover `/extract` through the patched-parser unit test only.
- Acceptance criteria: unit coverage 100%, integration ≥95%; no new dependency.
- Commit: `fix(input): replace lone surrogates and limit pdf and docx unpacking`
- [x] Done
- [x] Approved

### Session 16: PR review: error catalog in services, extraction error handler, response builders
- Goal: the PR #4 review comments, a refactor with the same wire format. SPEC §10 (error split: `services/errors.py`
  with `ErrorCode`, `DEFAULT_MESSAGES`, `AppError(code, message=None, headers=None)`; `api/errors.py` with
  `HTTP_STATUS`, `extraction_error_handler`; router prefixes; `from_domain` builders in `api/schemas.py`), core §2.2
  (file layout).
- Files to touch: `services/errors.py` (new), `api/errors.py`, `api/app.py`, `api/schemas.py`, `api/dependencies.py`,
  `api/routes/extract.py`, `api/routes/evaluation.py`, `api/routes/vacancy.py`, `api/routes/requirements.py`,
  `api/routes/resumes.py`, `services/requirements_service.py`, `services/resumes_service.py`,
  `services/session_locks.py`, `services/text_checks.py`; tests: `tests/unit/llm_resume_screening/services/errors_test.py`
  (new), `tests/unit/llm_resume_screening/api/errors_test.py`, `tests/unit/llm_resume_screening/api/schemas_test.py`,
  and every test that imports `AppError`/`SESSION_NOT_FOUND_MESSAGE` from `api.errors` or builds `AppError(<status>, …)`
  (`api/dependencies_test.py`, `api/routes/requirements_test.py`, `api/routes/resumes_test.py`,
  `services/session_locks_test.py`, plus any others `tokensave_search`/grep finds), `tests/integration/api_services_test.py`
  only if an extraction-handler pair test is missing.
- Steps:
  1. `services/errors.py`: `ErrorCode(StrEnum)` with one member per row of the SPEC §10 table (member name = upper-case
     code); `DEFAULT_MESSAGES` with exactly the fixed-message rows, texts copied from the table; `AppError` as in the
     SPEC. Remove `SESSION_NOT_FOUND_MESSAGE` (its text lives in `DEFAULT_MESSAGES`).
  2. `api/errors.py`: drop `AppError`; add `HTTP_STATUS` (every member), make `app_error_handler` use it; update
     `llm_error_to_app_error`; add `EXTRACTION_ERROR_TYPES` and `extraction_error_handler`. `api/app.py` registers it
     for each type like `LLM_ERROR_TYPES`.
  3. Every raise site imports `AppError, ErrorCode` from `services.errors`: fixed-message codes become
     `AppError(ErrorCode.X)`; dynamic ones `AppError(ErrorCode.X, f"…")` with the current text.
  4. `api/routes/extract.py`: `APIRouter(prefix="/extract")`, `@router.post("")`; remove `STATUS_BY_CODE` and the
     `try`/`except`. URL unchanged (`POST /api/extract`).
  5. `api/schemas.py`: add the three `from_domain` classmethods; remove `_to_out`/`_to_list_out` from
     `routes/requirements.py` and `_to_out` from `routes/resumes.py`, calling the classmethods instead.
- Tests to write first (red):
  - unit, `services/errors_test.py`: `AppError(code)` takes `DEFAULT_MESSAGES[code]` (parametrized over every key);
    an explicit message wins; headers are kept; `set(ErrorCode)` values equal the SPEC §10 codes (literal list, the
    wire format); `DEFAULT_MESSAGES` equals the SPEC's fixed texts (literal mapping); `services/errors.py` does not
    import `fastapi` or `starlette` (inspect the module's source or `sys.modules` after a fresh import in a subprocess-free
    way, e.g. `ast` over the file).
  - unit, `api/errors_test.py`: `set(HTTP_STATUS) == set(ErrorCode)`; parametrized code → status equal to the SPEC table
    (literals); the handler uses the catalog status and keeps the body/headers; `extraction_error_handler` maps each of
    the three types to 413/415/422 with `str(error)` as message; the existing LLM mapping tests updated to the new
    signature.
  - unit, `api/schemas_test.py`: `RequirementOut.from_domain` drops `session_id` and sets `text_too_long` at the
    allowed length (False) and one over (True); `RequirementsOut.from_domain` carries items, `approved` and the category
    limits; `ResumeOut.from_domain` sets `char_count = len(text)` and copies id, filename, status, error.
  - unit, `api/routes/extract_test.py`: 413/415/422 still come back with the same bodies through the app (existing
    tests keep passing; if a test patched the route's `try` path, update it to go through the handler).
  - Existing tests that build `AppError(<status>, "<code>", …)` switch to `AppError(ErrorCode.X, …)`: a mechanical
    signature change, assertions on status/code/message unchanged; list them in the report.
- Amendment (user, before approval): statuses as `http.HTTPStatus`. Replace every bare HTTP number in `src` with
  `HTTPStatus.X`: the `HTTP_STATUS` values in `api/errors.py` (type `Mapping[ErrorCode, HTTPStatus]`) and the route
  `status_code=201/202/204` arguments and `Response(status_code=204)` returns in `routes/sessions.py`,
  `requirements.py`, `resumes.py`, `evaluation.py`. Tests keep literal numbers. Test first (red): in
  `api/errors_test.py`, every `HTTP_STATUS` value is an `HTTPStatus` instance (`type(v) is HTTPStatus`). Amend the
  Session 16 commit (HEAD, unpushed) instead of a new commit.
- Acceptance criteria: response bodies, statuses and headers of every route unchanged (the existing route and
  integration tests pass with only import/constructor edits); no `AppError(` with an integer anywhere in `src`; no
  `STATUS_BY_CODE`, `SESSION_NOT_FOUND_MESSAGE` or `_to_out` left; `services/` imports nothing from `api/` or FastAPI
  for errors; unit coverage 100%, integration ≥95%.
- Commit: `refactor(api): move error codes to services, add extraction handler and response builders`
- [x] Done
- [x] Approved
