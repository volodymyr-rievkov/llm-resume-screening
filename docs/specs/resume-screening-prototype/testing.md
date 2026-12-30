# SPEC: Resume screening prototype, part `testing`

Testing (section 13). Read [`SPEC.md`](SPEC.md) first: it holds the scope and the index of parts; section numbers are global.

## 13. Testing

- Unit tests mirror `src/` under `tests/unit/` (e.g. `tests/unit/llm_resume_screening/domain/scoring_test.py`);
  coverage of `src` must stay at the CI thresholds (13.1).
- `FakeLlmClient` in `tests/shared/fake_llm.py`: constructed with a list of responses (`str` or `LlmError`
  instances), returns them in order, records every `LlmRequest`, `model` = `"fake-model"`. `GatedLlmClient` beside it holds
  every call until the test releases it. It is shared because
  both unit and integration tests need it; this is a deliberate exception to "tests/shared holds factories and
  constants only". The same exception covers `tests/shared/llm_responses.py` (builders of scripted extraction,
  repair and ratings JSON) and the `sleep`/`sleeps` recording fixtures in `tests/conftest.py`.
- Factories (polyfactory) in `tests/shared/factories/` build the domain and storage models, `EvaluationOutcome`, `LlmRequest`,
  `LlmProfile` and `Settings` (with a dummy key). File factories there build the bytes of real PDF, DOCX and ZIP files, among
  them structured, encrypted and highly compressed ones.
- No real network, clock or sleep in unit tests: `now` and `sleep` are injected; `OpenAiCompatibleClient` unit tests
  patch the SDK with `mocker.patch.object`; its integration test uses `httpx2.MockTransport`.
- Frontend tests (Vitest, MSW, Playwright): 11.10.
- Integration tests (one real pair each, in `tests/integration/`):
  `repository_sqlite_test.py` (Repository ↔ SQLite file in `tmp_path`),
  `extraction_parsers_test.py` (extract_text ↔ pypdf/python-docx on factory bytes),
  `settings_env_file_test.py` (Settings/get_settings ↔ a real `.env` file in `tmp_path`),
  `settings_env_example_test.py` (Settings ↔ the repo's `.env.example`: it has the two sections of 3.3 in order, the keys of the
  backend section equal the upper-cased field names of `Settings`, and loading it gives every field default, both `<T>_LLM_API_KEY` empty),
  `extraction_cleaning_test.py` (extract_text ↔ clean_text on factory PDF/DOCX/TXT bytes),
  `cleaning_quotes_test.py` (clean_text ↔ quote_exists on noisy raw text),
  `rules_scoring_test.py` (scoring ↔ the real `CATEGORY_WEIGHTS`: score, group, counts, ranking),
  `openai_client_sdk_test.py` (OpenAiCompatibleClient ↔ openai SDK over `httpx2.MockTransport`: request body has
  `response_format`, `reasoning_effort`, `max_completion_tokens`; 429 with `retry-after: 7` → `retry_after_seconds
  == 7.0`; 500 → `LlmTransientError`; 400 → `LlmProviderError` that is not `LlmTransientError`; a transport that
  raises `httpx2.ConnectError` → `LlmTransientError`; `finish_reason: "length"` → `LlmProviderError` with the 7.1
  message; 401 whose body holds a secret → `PROVIDER_AUTH_MESSAGE` with 401 and no body text; 429 with
  `retry-after: inf` → `retry_after_seconds is None`),
  `requirements_extractor_llm_test.py` (extract_requirements ↔ the real `llm` package: `call_with_retries`,
  prompts, schemas and response models, with FakeLlmClient as the provider and a recording `sleep`),
  `resume_evaluator_llm_test.py` (evaluate_resume ↔ the same real `llm` package, FakeLlmClient and recording
  `sleep`; includes the length tolerance at its boundaries),
  `evaluation_runner_repository_test.py` (runner ↔ Repository with FakeLlmClient),
  `app_lifespan_test.py` (the `create_app` lifespan ↔ Repository and EvaluationRunner on real SQLite in `tmp_path`:
  the hourly cleanup loop, driven by an injected `sleep` and clock, deletes an expired session and keeps a fresh
  one; leaving the lifespan while a resume is being evaluated leaves it PENDING in the database),
  `api_services_test.py` (routes ↔ services through `httpx.AsyncClient(transport=ASGITransport(app))`, real SQLite,
  FakeLlmClient: full flow vacancy → extract → upload → evaluate → edit requirements → evaluate the missing ratings → results → CSV).

### 13.1 CI

Workflows in `.github/workflows/`, on pull requests to `master`. The backend and the frontend are kept apart: each has its own workflows, and the name of
a workflow and its jobs begins with the part. What concerns the whole repository has no prefix.

| Workflow | Jobs | Checks |
|---|---|---|
| `backend-tests.yaml` | `backend-unit-tests`, `backend-integration-tests`, `backend-coverage` | pytest; each test job uploads its coverage |
| `frontend-tests.yaml` | `frontend-unit-tests`, `frontend-coverage` | 11.10 |
| `frontend-lint.yaml` | `frontend-lint` | 11.10; not a pre-commit hook, so that a backend commit needs no Node |
| `e2e-playwright.yaml` | `e2e-playwright` | 11.11 |
| `backend-docker-build.yaml` | `backend-docker-build` | the image builds and `/api/health` answers; [`dockerization`](../dockerization/SPEC.md) section 8 |
| `frontend-docker-build.yaml` | `frontend-docker-build` | the image builds with a valid nginx configuration and the page answers; [`dockerization`](../dockerization/SPEC.md) section 8 |
| `pre-commit-checks.yaml`, `commit-msg-checks.yaml` | the same names | the hooks on all files; the commit messages |
| `backend-coverage-check.yaml`, `frontend-coverage-check.yaml` | `backend`; `frontend` | only called by the test workflow of the part |

**When they run:** only on pull requests to `master`, whose required checks are the gate before a merge. No run after the merge: a pull request is
already tested merged with `master`. A new push to a pull request cancels the runs of the push before it (`concurrency` with
`cancel-in-progress` in every workflow with the `pull_request` trigger). The two coverage workflows have none: a called workflow would get the group of its caller and cancel it.

**Time limits:** every job has `timeout-minutes`, about three times its longest successful run, rounded up to a minute and at least 2, because
GitHub itself is sometimes slow: 2 minutes for most jobs, 3 for the unit tests, the end-to-end tests and the Docker builds. The slowest job is
`frontend-unit-tests` with 78 s (2026-12-30, 62 runs).

**Caches:** `uv` and npm packages through their setup actions. `commit-msg-checks` also caches the environment of its hook, which
makes the job about 10 s shorter; the Python location is in the key because the environment depends on it. `pre-commit-checks` has no such cache:
it gained nothing there. Docker layers are not cached: the images build in 15–20 s without it.

**Coverage:** the thresholds are only in the two coverage workflows; their values are read there and not repeated in the documents. Each is a reusable workflow
called by the tests of its part, because reports are shared only within one run. They are two files, not one with a job for each part: a call would show the job
of the other part as skipped.

| Threshold | Report (artifact, kept for 1 day) |
|---|---|
| `BACKEND_UNIT_COVERAGE_THRESHOLD` | `backend-coverage-unit` |
| `BACKEND_INTEGRATION_COVERAGE_THRESHOLD` | `backend-coverage-integration` |
| `BACKEND_COMBINED_COVERAGE_THRESHOLD` | both, combined |
| `FRONTEND_UNIT_COVERAGE_THRESHOLD` | `frontend-coverage-unit`: statements, branches, functions and lines, read from `coverage-summary.json` |

A local run only shows the coverage and does not fail below a threshold.
