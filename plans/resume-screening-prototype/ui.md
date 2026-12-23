# PLAN: Resume screening prototype, block `ui`

Part of `plans/resume-screening-prototype/PLAN.md`: its "How to execute" rules and session report apply.

## ui

Streamlit frontend, sample script, README. Branch `feat/resume-screening-prototype-ui`.

### Session 1: UI settings and API client
- Goal: `UiSettings`, `ApiClient`, `ApiError`.
- Files to touch: `src/llm_resume_screening/ui/__init__.py`, `ui/settings.py`, `ui/api_client.py`,
  `.env.example`, unit tests, `tests/integration/ui_client_api_test.py`,
  `tests/integration/settings_env_example_test.py`.
- Steps: SPEC §3.2 and §11.1; add `API_BASE_URL` and `UI_POLL_SECONDS` to `.env.example`. Extend
  `settings_env_example_test.py` (SPEC §13) so the expected keys are the fields of `Settings` and `UiSettings` and the
  defaults check covers `UiSettings` too.
- Tests to write first (red):
  - unit with `httpx.MockTransport`: each method's method, path and body; response parsed into the UI models;
    non-2xx with the SPEC body → `ApiError(status, code, message)`; non-2xx without that body (e.g. FastAPI
    validation 422) → `ApiError` with code `http_error` and the raw text;
  - integration: `ApiClient` over `fastapi.testclient.TestClient(create_app(..., extraction_client=FakeLlmClient(...),
    evaluation_client=FakeLlmClient(...)))`
    (TestClient is an `httpx.Client`): create session, put vacancy, extract requirements, upload a resume,
    error mapping for a 404.
- Acceptance criteria: the UI package imports nothing from `api`, `services`, `storage`, `llm`, `domain`, `text`
  (a unit test scans `ui/*.py` imports with `ast`).
- Out of scope: views.
- Commit: `feature(ui): add ui settings and api client`
- [ ] Done
- [ ] Approved

### Session 2: App shell, session and vacancy views
- Goal: `ui/app.py`, `views/session.py`, `views/vacancy.py`.
- Files to touch: those files, `ui/views/__init__.py`, unit tests using `streamlit.testing.v1.AppTest`
  (`AppTest.from_function` or `from_file`), with `ApiClient` methods patched via `mocker.patch.object`.
- Tests to write first (red): no session param → session created and param set; unknown session (ApiError 404) →
  new session; sidebar shows the unmasked-data warning; "Clear session" dialog deletes and recreates; vacancy from
  text; from file with over-limit text → warning and cut text sent; extract error → `st.error`; existing vacancy →
  replace dialog with CSV download; save triggers extraction; same text (`changed=false`) → "Vacancy unchanged." and
  no extraction.
- Acceptance criteria: SPEC §11.2–11.3 texts used verbatim.
- Out of scope: other tabs.
- Commit: `feature(ui): add app shell, session and vacancy views`
- [ ] Done
- [ ] Approved

### Session 3: Requirements view
- Goal: `views/requirements.py` per SPEC §11.4.
- Tests to write first (red): sections with included/limit; Not included section; badges; both flags; edit, add,
  delete call the client; `category_full` error shown; Approve disabled with no included requirement and
  enabled with an included too-long text (the warning is shown);
  approved view is read-only with the notice; "Re-extract requirements" calls extract directly before approval and,
  when approved, opens the warning dialog (CSV download; Re-extract sends `replace=true`; Cancel sends nothing); the no-critical notice (SPEC §11.4) is shown before approval when no
  included requirement is critical (none at all, or only excluded ones), hidden when one is included, hidden after
  approval.
- Commit: `feature(ui): add requirements view`
- [ ] Done
- [ ] Approved

### Session 4: Resumes view
- Goal: `views/resumes.py` per SPEC §11.5.
- Tests to write first (red): multi-upload outcomes (added, duplicate, rejected with message, cut with warning);
  table rows; preview loads text on open with the caption; delete; retry only for failed; Evaluate disabled before
  approval and with nothing pending; progress fragment shows `(done + failed) / total`.
- Commit: `feature(ui): add resumes view with evaluation progress`
- [ ] Done
- [ ] Approved

### Session 5: Results view
- Goal: `views/results.py` per SPEC §11.6.
- Tests to write first (red): table columns (incl. the per-candidate Model) and group labels; `x/y` and `–` for empty categories; ⚠ blank when 0;
  caption; details table with the unconfirmed flag; not-evaluated table; CSV download bytes; results refetched only
  when evaluation counts change.
- Commit: `feature(ui): add results view and csv download`
- [ ] Done
- [ ] Approved

### Session 6: Sample export script and README
- Goal: SPEC §12 script and run instructions.
- Files to touch: `scripts/export_samples.py`, `README.md`.
- Steps: implement the script (PEP 723 header, argparse, seed). README: `.env` setup from `.env.example`, both run
  commands (SPEC §2), sample export command, the test-data-only warning.
- Tests: none (SPEC §12: not covered by tests). Run it once locally against `sample_data/` and confirm files are
  written to the gitignored `samples/`.
- Acceptance criteria: pre-commit passes on the script; README commands work.
- Manual check by the human (SPEC §14.1): full flow in the browser against Groq with the exported samples.
- Commit: `docs(readme): add run instructions and sample export script`
- [ ] Done
- [ ] Approved
