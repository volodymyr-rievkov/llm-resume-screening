# SPEC: Resume screening prototype, part `testing`

Testing (section 13). Read [`SPEC.md`](SPEC.md) first: it holds the scope and the index of parts; section numbers are global.

## 13. Testing

- Unit tests mirror `src/` under `tests/unit/` (e.g. `tests/unit/llm_resume_screening/domain/scoring_test.py`);
  coverage of `src` must stay at the CI thresholds (unit 100%).
- `FakeLlmClient` in `tests/shared/fake_llm.py`: constructed with a list of responses (`str` or `LlmError`
  instances), returns them in order, records every `LlmRequest`, `model` = `"fake-model"`. It is shared because
  both unit and integration tests need it; this is a deliberate exception to "tests/shared holds factories and
  constants only". The same exception covers `tests/shared/llm_responses.py` (builders of scripted extraction,
  repair and ratings JSON) and the `sleep`/`sleeps` recording fixtures in `tests/conftest.py`.
- Factories (polyfactory) in `tests/shared/factories/` for `Session`, `Requirement`, `Resume`, `Rating`,
  `RatingDraft`, `Settings` (with a dummy key), plus `pdf_bytes(text)` (minimal hand-written PDF with Helvetica,
  ASCII text) and `docx_bytes(paragraphs, table_cells)` (via python-docx into `BytesIO`),
  `structured_docx_bytes()` (content controls, nested table, merged cells, text box) and `encrypted_pdf_bytes(...)`.
- No real network, clock or sleep in unit tests: `now` and `sleep` are injected; `OpenAiCompatibleClient` unit tests
  patch the SDK with `mocker.patch.object`; its integration test uses `httpx2.MockTransport`.
- Streamlit views: unit-tested with `streamlit.testing.v1.AppTest`, `ApiClient` methods patched with
  `mocker.patch.object`.
- Integration tests (one real pair each, in `tests/integration/`):
  `repository_sqlite_test.py` (Repository ↔ SQLite file in `tmp_path`),
  `extraction_parsers_test.py` (extract_text ↔ pypdf/python-docx on factory bytes),
  `settings_env_file_test.py` (Settings/get_settings ↔ a real `.env` file in `tmp_path`),
  `settings_env_example_test.py` (Settings ↔ the repo's `.env.example`: its keys equal the upper-cased field names of
  `Settings` (plus `UiSettings` from block `ui`), and loading it gives every field default, both `<T>_LLM_API_KEY` empty),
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
  FakeLlmClient: full flow vacancy → extract → upload → evaluate → edit requirements → evaluate the missing ratings → results → CSV),
  `ui_client_api_test.py` (ApiClient ↔ FastAPI app via `TestClient`).

