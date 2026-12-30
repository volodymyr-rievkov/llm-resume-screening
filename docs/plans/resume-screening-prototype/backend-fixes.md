# PLAN: Resume screening prototype, block `backend-fixes`

> **Completed: every session is done and approved.** This file is history, not a source of truth. The current state is in
> [the spec](../../specs/resume-screening-prototype/SPEC.md); sections, texts and names cited here are those of the time of the work and may have changed since.
> What was suggested or deferred along the way is in the [backlog](../../specs/backlog/SPEC.md).

Read [`PLAN.md`](PLAN.md) first: execution rules, session report format and the index of blocks.

## backend-fixes

Fixes from the full code review of the merged backend, plus one change of behaviour: requirements are never locked, and
only missing ratings are requested from the LLM. Branch `feat/resume-screening-prototype-backend-fixes`, sessions in
order.

Rules for every session of this block:
- The SPEC already describes the state **after the last session**. Until then the code of later sessions still follows the old
  behaviour (approval, `/extract`, retry route). Implement only what the session names, and don't report the rest as
  a contradiction.
- `src/…` paths are relative to `src/llm_resume_screening/`, `unit/…` to `tests/unit/llm_resume_screening/`.
- A test listed under **Replaces** asserts a rule that the SPEC changed. Rewrite it for the new rule (rename it when its
  name states the old one) and list it in the report. Every other existing test keeps passing unchanged, except for
  mechanical edits (imports, constructor arguments, URLs), which the report also lists.
- Every session: unit coverage 100%, integration ≥95%, all gates green.

### Session 1: Quote matching and text file encodings
- Goal: SPEC §5.3 (NFKC in `normalize_for_match`), §5.1 (`.txt`/`.md` decoding).
- Files to touch: `src/text/quotes.py`, `src/text/extraction.py`, `unit/text/quotes_test.py`,
  `unit/text/extraction_test.py`, `tests/integration/cleaning_quotes_test.py`,
  `tests/integration/extraction_cleaning_test.py`.
- Steps:
  1. `normalize_for_match`: `unicodedata.normalize("NFKC", text)` first, then the character map and whitespace as today.
  2. `_read_plain_text`: UTF-16 BOM → `utf-16`; else `utf-8-sig`, then `cp1251`. One place raises
     `UnreadableFileError("The text file cannot be decoded.")` for a failed last decode and for a decoded text that
     contains `"\0"`.
- Tests to write first (red):
  - unit, quotes: `quote_exists` is True for `№ 5` in `No 5`, `Python…` in `Python...`, `m²` in `m2`, and for the same
    pairs with the sides swapped; a different word is still not found.
  - unit, extraction: Cyrillic text as UTF-16 LE and BE with a BOM is decoded (parametrized, `.txt` and `.md`); UTF-16
    LE without a BOM, UTF-32 with a BOM and bytes with a NUL → UnreadableFileError with the message; a truncated
    UTF-16 file (BOM and an odd number of bytes) → UnreadableFileError. UTF-8 with BOM and cp1251 keep working.
  - integration, cleaning ↔ quotes: a raw text with `№`, `…` and `²` is cleaned, and the quote taken from the raw
    text is found in it.
  - integration, extraction ↔ cleaning: UTF-16 bytes → the clean text equals the original text.
- Replaces: the `double` case of `test_normalize_for_match`: `″` now gives `''`, not `"`.
- Commit: `fix(text): match quotes after nfkc and decode utf-16 text files`
- [x] Done
- [x] Approved

### Session 2: DOCX reading
- Goal: SPEC §5.1 (`.docx`: every `w:p` in document order).
- Files to touch: `src/text/extraction.py`, `tests/shared/factories/files.py`, `unit/text/extraction_test.py`,
  `tests/integration/extraction_parsers_test.py`.
- Steps:
  1. `structured_docx_bytes() -> bytes` in `tests/shared/factories/files.py`: one document with, in this order, a
     paragraph; a block content control; a paragraph with an inline content control; a table with a cell merged over 3
     columns that also holds a nested table; a table with a cell merged over 2 rows; a paragraph with a text box stored
     as `mc:AlternateContent` (the same text in `mc:Choice` and `mc:Fallback`); a last paragraph. python-docx cannot
     create content controls and text boxes: insert them with `docx.oxml.parse_xml`. Each part has its own text.
  2. `_read_docx` and `_paragraph_text` as in the SPEC code block. The size check and the error mapping stay.
- Tests to write first (red):
  - integration, extraction ↔ python-docx: `structured_docx_bytes()` → the non-empty lines equal the expected texts, in
    document order, each exactly once. This one test covers all the reported cases; also assert separately
    (parametrized by text) that each text occurs once, so a failure names the missing or repeated part.
  - unit, extraction: a paragraph with a tab and a line break keeps them; an empty document gives an empty text; a
    table **between** two paragraphs is read between them.
- Keep passing: `test_docx_paragraphs_then_table_cells` and `test_docx_paragraphs_then_table_cells_in_order` (their
  tables come last). If a unit test patches `Document` with a mock that has no real body, build real bytes with
  `docx_bytes` instead; assertions stay the same.
- Commit: `fix(text): read all docx paragraphs once and in document order`
- [x] Done
- [x] Approved

### Session 3: Restricted PDFs and the `/files/text` route
- Goal: SPEC §5.1 (encrypted PDF with an empty user password), §2.1 (`pypdf[crypto]`), §10 (`POST /files/text`,
  extraction and cleaning in one thread call).
- Files to touch: `pyproject.toml` and `uv.lock` (only through `uv add "pypdf[crypto]"`), `src/text/extraction.py`,
  `src/api/routes/extract.py` → `src/api/routes/files.py` (`git mv`), `src/api/app.py`, `src/api/schemas.py`
  (`ExtractOut` → `FileTextOut`), `tests/shared/factories/files.py`, `unit/text/extraction_test.py`,
  `unit/api/routes/extract_test.py` → `unit/api/routes/files_test.py` (`git mv`),
  `tests/integration/extraction_parsers_test.py`, `tests/integration/api_services_test.py` (URL).
- Steps:
  1. `encrypted_pdf_bytes(text: str, user_password: str, algorithm: str) -> bytes` in the file factories: `PdfWriter`
     cloned from `pdf_bytes(text)`, `encrypt(user_password, owner_password="owner", algorithm=algorithm)`.
  2. `_read_pdf`: `encrypted = reader.is_encrypted and reader.decrypt("") is PasswordType.NOT_DECRYPTED`; the rest
     stays.
  3. `routes/files.py`: `APIRouter(prefix="/files")`, `@router.post("/text")`, handler `read_file_text`. A private
     function `_clean_file_text(filename, data, max_bytes) -> str` returns `clean_text(extract_text(...))` and runs in
     one `asyncio.to_thread` call. The length check and the response stay on the event loop. No alias for the old URL.
- Tests to write first (red):
  - integration, extraction ↔ pypdf: a file with an empty user password is read for `RC4-128`, `AES-128` and `AES-256`
    (parametrized); with the user password `secret` → UnreadableFileError "The PDF file is encrypted." for each.
  - unit, extraction: the reader is asked to decrypt with `""` only when the file is encrypted.
  - unit, route: `POST /api/files/text` returns the cleaned text and counts; `clean_text` runs outside the event loop
    thread (extend `test_extraction_runs_in_a_worker_thread` to record the thread of both functions);
    `POST /api/extract` → 404.
- Replaces: `test_pdf_encrypted_is_unreadable` (now: only when the empty password does not open it).
- Commit: `fix(files): open restricted pdfs and serve file text from its own route`
- [x] Done
- [x] Approved

### Session 4: Extraction keeps usable requirements
- Goal: SPEC §8.1 (an `LlmError` during a repair ends the repairs; a fix with an empty text is ignored).
- Files to touch: `src/services/requirements_extractor.py`, `unit/services/requirements_extractor_test.py`,
  `tests/integration/requirements_extractor_llm_test.py`, `tests/integration/api_services_test.py`.
- Steps:
  1. The repair loop of `extract_requirements` catches `LlmError` from `_repair_once` and leaves the loop; `_finalize`
     and the "none left" check run as usual. `_extract_once` is not wrapped.
  2. `_repair_once` skips a fix whose stripped text is empty. The first **usable** fix per id wins.
- Tests to write first (red):
  - unit: repair raises `LlmRateLimitError`, `LlmProviderError` (parametrized) → all items returned, the broken one with
    `quote_confirmed=False`; first repair fixes one of two items, second repair raises → the fix is kept; the same
    errors on the extraction request still propagate; a repair raises and no item has a text →
    `ExtractionFailedError`.
  - unit: a fix with an empty or blank text leaves the earlier text and quote; an empty fix followed by a usable one
    for the same id → the usable one is applied.
  - integration, API: a 429 with a long `retry-after` on the repair call → 200, the requirements are stored, one with
    `quote_confirmed=false`.
- Replaces: any case of `test_provider_error_propagates`, `test_rate_limit_error_propagates_unchanged_with_its_message`
  and `test_provider_failures_propagate` that raises during a repair (cases on the extraction request stay).
- Commit: `fix(requirements): keep extracted requirements when a repair fails`
- [x] Done
- [x] Approved

### Session 5: Evaluation returns usable ratings
- Goal: SPEC §8.4 (`EvaluationOutcome`, usable `last_item`, no exceptions), and the parts of §8.5 that consume it.
- Files to touch: `src/services/resume_evaluator.py`, `src/services/evaluation_runner.py`,
  `unit/services/resume_evaluator_test.py`, `unit/services/evaluation_runner_test.py`,
  `tests/integration/resume_evaluator_llm_test.py`, `tests/integration/evaluation_runner_repository_test.py`,
  `tests/shared/factories/domain.py` (`EvaluationOutcomeFactory`).
- Steps:
  1. `EvaluationOutcome` in `resume_evaluator.py`. Remove `EvaluationFailedError` and `EvaluationRateLimitedError`.
  2. `absorb` stores an item in `last_item` only when its explanation is not empty, so an item there is always usable.
  3. `_collect` catches `LlmError`, keeps it on the internal outcome and leaves the loop. The assembly step skips ids
     without a usable item and derives `error` and `rate_limited` as in SPEC §8.4 steps 6–7.
  4. Runner `_process`: set the stop event first when `outcome.rate_limited`; `save_ratings` when there are ratings;
     then DONE or FAILED with the error. Pass `model=client.model` when there are ratings. The handlers for unexpected
     errors and cancellation stay. It still sends all included requirements (missing only: Session 7).
- Tests to write first (red):
  - unit, evaluator: a later empty explanation keeps the earlier usable item (rating returned, unconfirmed when its
    quote had a problem), `error` None; one of three ids never usable → the other two are returned with the fixed error;
    429 on the first call → no ratings, `error` = the message, `rate_limited` True; 429 on the retry with a usable item
    for every id → all ratings, `error` None, `rate_limited` True; 429 on the retry with one id unrated → the rest
    returned, `error` set; the same for `LlmProviderError` with the `Provider error: ` prefix and `rate_limited` False;
    no requirements → empty outcome and no LLM call.
  - unit, runner: an outcome with ratings and an error → ratings saved, FAILED with the error and the model; without
    ratings → `save_ratings` not called; `rate_limited` with `error` None → DONE **and** the batch stops.
  - integration, runner ↔ repository: 429 on the retry of the first resume with one rating missing → its other ratings
    are stored, it is FAILED, the second resume stays PENDING.
- Replaces: tests that expect the removed exceptions (`…_fails`, `test_rate_limit_after_all_retries_fails_evaluation`,
  `test_provider_error_fails_evaluation_without_waiting`, …): assert the outcome's `error`, `ratings` and
  `rate_limited` instead. Those where an empty explanation follows a usable item now succeed.
- Commit: `fix(evaluation): keep usable ratings when a resume cannot be fully rated`
- [x] Done
- [x] Approved

### Session 6: Repository: resume status follows the stored ratings
- Goal: SPEC §9.2 (resumes reset, `COALESCE` model, ratings upsert, ratings of a changed text deleted, status refresh,
  `requeue_failed`, `list_rated_requirement_ids`). Approval stays in the schema until Session 8.
- Files to touch: `src/storage/repository.py`, `unit/storage/repository_test.py`,
  `tests/integration/repository_sqlite_test.py`, `tests/integration/api_services_test.py` (vacancy change).
- Steps:
  1. Private `_reset_resumes(session_id)`, used by `set_vacancy` (instead of deleting the resumes) and
     `replace_requirements`.
  2. `set_resume_status`: `model = COALESCE(?, model)`.
  3. `save_ratings`: no delete; `INSERT … ON CONFLICT(resume_id, requirement_id) DO UPDATE` of the four value columns.
  4. `update_requirement`: before the update, delete the requirement's ratings when the stored text differs (one
     statement that compares inside SQL, scoped by id and session).
  5. `_refresh_resume_statuses(session_id)` with the two statements of the SPEC, called at the end of
     `add_requirement`, `update_requirement`, `delete_requirement`.
  6. `requeue_failed` and `list_rated_requirement_ids`.
- Tests to write first (red), integration on real SQLite unless noted:
  - `set_vacancy` keeps the resumes: text, hash, filename and position unchanged, PENDING, `error` and `model` None;
    requirements and ratings gone; another session untouched.
  - Status refresh, each from a session with a fully rated DONE resume: add an included requirement → PENDING; add one
    with `included=False` → DONE; exclude one of two → DONE; exclude all → PENDING; include it again → DONE; change the
    category → DONE; change the text → that rating is gone, the others stay, PENDING; delete one of two → DONE.
  - A FAILED resume with partial ratings: its missing requirement is excluded → DONE, `error` None, `model` kept; an
    unrelated edit → still FAILED with its error. A PROCESSING resume and other sessions are never touched.
  - Upsert: saving ratings for one requirement keeps the others; saving again replaces its values.
  - `set_resume_status` without a model keeps the stored one. `requeue_failed` moves only FAILED resumes of the session
    and returns the count. `list_rated_requirement_ids` returns the ids of that resume only, or an empty set.
  - unit: each new or changed method commits once; a failing refresh rolls the edit back.
- Replaces: `test_set_vacancy_clears_resumes`, `test_set_vacancy_updates_session_and_clears_children_in_one_commit`,
  `test_set_resume_status_defaults_error_and_model_to_none`, `test_set_resume_status_with_and_without_error_and_model`,
  `test_save_ratings_replaces_existing_in_one_commit`, `test_save_ratings_replaces_existing_ratings` (now: per
  requirement), and any API test that expects resumes to disappear with a new vacancy.
- Commit: `feature(storage): keep resumes on vacancy change and derive status from ratings`
- [x] Done
- [x] Approved

### Session 7: Evaluate only missing ratings, no retry route
- Goal: SPEC §8.5 (requirements without a stored rating only; evaluation start queues failed resumes), §8.3 and §10
  (no retry).
- Files to touch: `src/services/evaluation_runner.py`, `src/services/resumes_service.py`, `src/services/errors.py` and
  `src/api/errors.py` (remove `invalid_state`), `src/api/routes/evaluation.py`, `src/api/routes/resumes.py`, their unit
  tests, `unit/api/routes/session_locking_test.py`, `tests/integration/evaluation_runner_repository_test.py`,
  `tests/integration/api_services_test.py`.
- Steps:
  1. Runner: `_process` reads `list_rated_requirement_ids(resume.id)` inside its `try` and passes only the requirements
     whose id is not in it.
  2. `start_evaluation`: after the approval check (removed in Session 8), `await repo.requeue_failed(fresh.id)`, then
     `runner.start`.
  3. `cancel`: after awaiting the cancelled task, `await self._repo.reset_processing(session_id)` (SPEC §8.5 "On cancel").
     `cancel_all` stays as is: the next startup resets.
  4. Remove `retry_resume`, its route and `ErrorCode.INVALID_STATE` with its message and status.
- Tests to write first (red):
  - unit, runner: a resume with some rated requirements → `evaluate_resume` gets only the others; everything rated →
    an empty list and DONE; a failing `list_rated_requirement_ids` → FAILED with the fixed unexpected-error text.
  - unit, runner: a cancel that arrives while the FAILED status is being written → after `cancel` returns,
    `reset_processing` was awaited with the session id; `cancel` without a task does not call it. Integration, runner ↔
    repository: the same moment on real SQLite → no resume of the session is PROCESSING, and a new `start` finishes it.
  - unit, route: `requeue_failed` is awaited before `runner.start`, inside the lock; not called when the start is
    refused. `POST …/retry` → 404.
  - integration, runner ↔ repository: a FAILED resume with 1 of 2 ratings → `requeue_failed` and `start` → exactly one
    LLM request, whose schema enum and prompt hold only the missing requirement; both ratings stored, DONE.
  - integration, API: after a rate limit stopped the batch, one `POST evaluation` finishes the failed and the pending
    resumes; two simultaneous `POST evaluation` requests evaluate each resume once.
- Replaces: the retry tests of the service, the route and the locking test (removed with the feature); their scenarios
  move to `POST evaluation`: `test_resume_rules_text_delete_and_failed_retry_flow`,
  `test_double_retry_of_a_failed_resume_succeeds_once_and_evaluates_once`,
  `test_resume_retried_while_the_last_worker_is_exiting_is_evaluated`.
- Commit: `feature(evaluation): request only missing ratings and retry failed resumes on start`
- [x] Done
- [x] Approved

### Session 8: Requirements without approval
- Goal: SPEC §8.2, §8.5 (evaluation start), §4.1 (`Session`), §9.1 (schema), §10 (routes, errors, schemas), §13.
- Files to touch: `src/domain/models.py`, `src/storage/database.py`, `src/storage/repository.py`,
  `src/services/requirements_service.py`, `src/services/evaluation_runner.py`, `src/services/errors.py`,
  `src/api/errors.py`, `src/api/schemas.py`, `src/api/routes/requirements.py`, `src/api/routes/evaluation.py`,
  `src/api/routes/sessions.py`, their unit tests, `unit/api/routes/session_locking_test.py`,
  `tests/shared/factories/domain.py` if it names the field, `tests/integration/` tests that approve requirements.
- Steps:
  1. Remove `requirements_approved` from `Session`, the schema, the row mapping, `SessionOut` and every SQL statement;
     remove `set_requirements_approved`, `approve_requirements`, the approve route, `RequirementsOut.approved` and the
     codes `requirements_locked`, `requirements_approved`, `requirements_not_approved`.
  2. `requirements_exist`: `run_extraction` checks `repo.list_requirements` before the LLM call when `replace` is false.
  3. `add_requirement`, `update_requirement`, `delete_requirement` take the runner (order of parameters as in the SPEC)
     and cancel it after the checks and before the write. An update equal to the stored requirement returns at once.
     The routes pass the runner.
  4. `start_evaluation`: no included requirement → `no_included_requirements` (new message), then as in Session 7.
  5. Runner `_run`: no `get_session`; no included requirements → return False without claiming.
- Tests to write first (red):
  - unit, service: each mutation cancels the runner before the write (assert the call order); a refused mutation (every
    error code) and an update without a change neither cancel nor write; extraction with existing requirements and
    `replace=False` → `requirements_exist` and no LLM call, also when all are manual; with none stored → no `replace`
    needed.
  - unit, routes: `POST …/approve` → 405 (the path still matches `/{requirement_id}`); responses have no `approved` / `requirements_approved` key; evaluation without
    an included requirement → 409 with the new message, nothing queued or started.
  - integration, API ↔ services on real SQLite, evaluating two resumes first, then:
    - exclude a requirement → no new LLM request, scores recalculated, both still ranked;
    - change a category → no new LLM request, new score and group;
    - add a requirement → both resumes under `not_evaluated` as `pending`; `POST evaluation` → one request per resume
      with only the new requirement; both ranked with all ratings;
    - change a text → the same, only for that requirement;
    - exclude all → `results` answers 200 with nobody ranked; evaluation → 409; include them again → ranked, no LLM;
    - edit while a resume is being evaluated → 200, the evaluation is not running, that resume is `pending`, ratings
      already stored remain;
    - delete a resume → it is gone from the results and the ranks close up;
    - re-extract with `replace=true`, and a changed vacancy → resumes kept as `pending`, no ratings.
  - integration, database: `connect` on a file created with the old `sessions` table (with `requirements_approved INTEGER
    NOT NULL DEFAULT 0`) → sessions can be read and created.
- Replaces: every test of approval and locking. For each, state in the report whether it was removed with the feature
  or rewritten (e.g. `test_exclusion_racing_approval_…` → an exclusion racing an evaluation start,
  `test_approve_during_a_running_extraction_…` → an added requirement waiting for the extraction).
- Acceptance criteria: no `approv`, `locked` or `retry_resume` left in `src` or `tests` (search case-insensitively;
  the old-schema database test is the one exception).
- Commit: `feature(requirements): allow edits at any time and drop the approval step`
- [x] Done
- [x] Approved

### Session 9: Review of the block: repeated DOCX text, model stored with the ratings
- Goal: SPEC §5.1 (`.docx`, skipped runs), §8.5 (the worker loop), §9.2 (`save_ratings`, `set_resume_status`).
- Files to touch: `src/text/extraction.py`, `src/storage/repository.py`, `src/services/evaluation_runner.py`,
  `tests/shared/factories/files.py`, `unit/text/extraction_test.py`, `unit/storage/repository_test.py`,
  `unit/services/evaluation_runner_test.py`, `tests/integration/extraction_parsers_test.py`,
  `tests/integration/repository_sqlite_test.py`, `tests/integration/evaluation_runner_repository_test.py`, and every
  other test that calls `save_ratings` or passes `model` to `set_resume_status`.
- Steps:
  1. `extraction.py`: `_REPEATED`, `_belongs_to`, `_paragraph_text` and `_read_docx` as in the SPEC code block;
     `_FALLBACK` and the paragraph filter go away.
  2. `structured_docx_bytes`: add, before the closing paragraph, a paragraph with `mc:AlternateContent` directly around
     whole runs (the same text in `mc:Choice` and `mc:Fallback`), and a tracked move (one paragraph whose run is in
     `w:moveFrom`, a later one with the same text in `w:moveTo`). Add their texts to `STRUCTURED_DOCX_LINES`, once each.
  3. `save_ratings(resume_id, drafts, model)`: upsert the ratings, then `UPDATE resumes SET model = ? WHERE id = ?`, in
     the same transaction. `set_resume_status` loses `model` and no longer writes that column.
  4. Runner: `if outcome.ratings:` save them with `self._client.model`; the status writes pass no model.
     `_save_ratings` goes away if it only wraps that call. The FAILED write of an evaluation error stays outside the
     `except` handlers.
- Tests to write first (red):
  - integration, extraction ↔ python-docx: the existing once-per-text and order tests cover the two new parts through
    `STRUCTURED_DOCX_LINES`; the moved text is read at its new place.
  - integration, repository: after `save_ratings` the resume has the model without any status write; a failing draft
    rolls back the ratings **and** the model; `set_resume_status` keeps the model for every status.
  - integration, runner ↔ repository: a cancel that arrives while the DONE status is being written, then a category
    change of a requirement → the resume is DONE with its ratings **and** the model, and no new LLM request was made.
  - unit, runner: ratings are saved together with the client's model; an outcome without ratings saves nothing.
- Replaces: assertions that pass or expect `model` in `set_resume_status`
  (`test_set_resume_status_without_error_and_model_passes_none_for_both`,
  `test_set_resume_status_writes_the_error_and_keeps_the_model_when_none` and the runner's status assertions).
- Commit: `fix(evaluation): store the model with the ratings and skip repeated docx text`
- [x] Done
- [x] Approved
