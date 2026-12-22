# PLAN: Resume screening prototype, block `backend`

Part of `plans/resume-screening-prototype/PLAN.md`: its "How to execute" rules and session report apply.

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
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

### Session 5: Results and CSV export
- Goal: SPEC §8.6 and §8.7.
- Files to touch: `services/results_service.py`, `services/csv_export.py`, their unit tests.
- Tests to write first (red):
  - results: ranking by group then score then position; rank 1-based; score rounded to 1 decimal after sorting
    (two scores 70.04 and 70.06 keep their order); counts and `unconfirmed_count`; ratings ordered like the LLM
    ids; not-evaluated list by position includes PENDING, PROCESSING and FAILED with errors; no DONE resumes →
    empty `evaluated`; requirements excluded after rating are ignored.
  - CSV: exact header; one row per rating; not-evaluated rows with empty columns; `yes`/`no`; quotes with commas,
    newlines and Cyrillic round-trip through `csv.reader`; `\r\n` line ends.
- Acceptance criteria: matches SPEC §8.6–8.7.
- Out of scope: routes.
- Commit: `feature(results): add ranked results and csv export`
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved
