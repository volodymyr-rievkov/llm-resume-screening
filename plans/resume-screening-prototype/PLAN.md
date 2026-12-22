# PLAN: Resume screening prototype

Spec: `specs/resume-screening-prototype/SPEC.md` (cited as "SPEC §N"). The SPEC is the source of truth for every
name, signature, text and rule; this plan only orders the work. If the SPEC is wrong or silent, stop and report.

## How to execute

- One block = one branch `feat/resume-screening-prototype-<block>`, created from `master` after the previous block
  is merged. Blocks run in order: `core` → `llm` → `backend` → `ui`.
- One session = one commit. Follow CLAUDE.md: tests first and seen red, `mocker.patch.object`, factories via
  `XFactory.build(...)`, fixtures in the nearest `conftest.py`, no real network, clock or sleep in unit tests.
- Unit tests mirror `src/` under `tests/unit/` (e.g. `src/llm_resume_screening/domain/scoring.py` →
  `tests/unit/llm_resume_screening/domain/scoring_test.py`). Every session keeps unit coverage of `src` at 100%.
- Gate before each commit: `uv run pre-commit run --all-files`, `uv run pytest -m unit`,
  `uv run pytest -m integration`. Until the first integration test exists (core Session 5), `-m integration`
  exits with code 5 ("no tests collected"); that is expected and not a failure.
- Commit messages: commitlint rules (`commitlint.config.js`): type in `feature|fix|test|docs|ci|refactor|revert`,
  a scope of ≥3 chars, subject 10–100 chars without a trailing period, a body of ≥30 chars, and the
  `Co-Authored-By` line of the implementing model.
- Each session lists its commit message header; write a short body describing what was added.

### Session report (the implementer's final message)

```
Session <block> <N>: <title>
- Commit: <sha> <header>
- Files changed: <list>
- Tests added (seen red first: yes/no, with the failure reason): <list>
- Gates: pre-commit <ok/fail>, unit <ok/fail, coverage %>, integration <ok/fail>
- Deviations from the plan or SPEC: <none | list>
- Open issues / blockers: <none | list>
```

## core

Foundation: dependencies, test infrastructure, settings, domain, text processing. Branch
`feat/resume-screening-prototype-core`.

### Session 1: Dependencies, test infrastructure and settings
- Goal: install every runtime and dev dependency, set up the test tree, and add backend `Settings`.
- Files to touch: `pyproject.toml`, `uv.lock`, `.gitignore`, `.env.example`, `.streamlit/config.toml`,
  `src/llm_resume_screening/config.py`, `tests/conftest.py`, `tests/shared/__init__.py`,
  `tests/shared/factories/__init__.py`, `tests/shared/factories/settings.py`,
  `tests/unit/llm_resume_screening/config_test.py`, `tests/integration/.gitkeep`.
- Steps:
  1. `uv add` and `uv add --dev` exactly the packages in SPEC §2.1. In `[tool.pytest.ini_options]` add
     `asyncio_mode = "auto"` and `asyncio_default_fixture_loop_scope = "function"`.
  2. Ruff per-file-ignores `"scripts/*" = ["INP001", "T201"]` (SPEC §12). `.gitignore`: `data/`, `samples/`.
  3. `.streamlit/config.toml` per SPEC §3.3.
  4. `tests/conftest.py`: a `pytest_collection_modifyitems` hook that adds the `unit` marker to items whose path is
     under `tests/unit/` and `integration` under `tests/integration/` (CLAUDE.md "Markers come from the
     directory").
  5. `config.py`: `Settings` and `get_settings` per SPEC §3.1, with the listed constraints as pydantic field
     constraints (`ge`, `gt`). `.env.example`: every SPEC §3.1 variable with its default and a one-line note.
  6. `SettingsFactory` (polyfactory `ModelFactory[Settings]`) returning valid defaults and
     `LLM_API_KEY="test-key"`; it must not read a real `.env` (build with `_env_file=None` or explicit fields).
- Tests to write first (red):
  - defaults equal the SPEC §3.1 table when only `LLM_API_KEY` is set (`monkeypatch.setenv`, `_env_file=None`);
  - missing `LLM_API_KEY` → `ValidationError`;
  - parametrized boundary rejects: `LLM_MAX_CONCURRENCY=0`, `LLM_VALIDATION_RETRIES=-1`, `MAX_TEXT_CHARS=0`,
    `MIN_TEXT_CHARS=0`, `MAX_QUOTE_CHARS=9`, `SESSION_TTL_HOURS=0`, `LLM_REASONING_EFFORT="extreme"`;
  - boundary accepts: `LLM_VALIDATION_RETRIES=0`, `MAX_QUOTE_CHARS=10`;
  - `get_settings()` returns the same object twice (clear the cache in a fixture).
  - The marker hook has no test of its own; running `-m unit` and seeing the config tests collected checks it.
- Acceptance criteria: `uv run pytest -m unit` collects and passes the config tests; `.env.example` keys equal the
  `Settings` field names.
- Out of scope: `UiSettings` (block `ui`).
- Commit: `feature(config): add dependencies, test setup and backend settings`
- [x] Done
- [x] Approved

### Session 2: Domain models and rules
- Goal: all domain enums and entities, category limits and weights, and their factories.
- Files to touch: `src/llm_resume_screening/domain/__init__.py`, `domain/models.py`, `domain/rules.py`,
  `tests/shared/factories/domain.py`, `tests/unit/llm_resume_screening/domain/models_test.py`,
  `tests/unit/llm_resume_screening/domain/rules_test.py`.
- Steps: implement SPEC §4.1 and §4.2. `RatingDraft` also lives in `domain/models.py` (SPEC §8.4 fields:
  `requirement_id`, `rating`, `explanation`, `quote`, `evidence_confirmed`). Factories: `SessionFactory`,
  `RequirementFactory`, `ResumeFactory`, `RatingFactory`, `RatingDraftFactory` (polyfactory, valid values:
  rating 0 → `quote=None, evidence_confirmed=True`).
- Tests to write first (red):
  - enum values equal the SPEC strings (one parametrized test);
  - models are frozen (assignment raises `ValidationError`);
  - `Rating` rejects `rating=3` and `rating=-1`;
  - `CATEGORY_LIMITS` and `CATEGORY_WEIGHTS` values; weights sum to 1.0 (`math.isclose`); both cover every
    `Category`.
- Acceptance criteria: SPEC §4.1–4.2 match exactly; unit coverage 100%.
- Out of scope: scoring.
- Commit: `feature(domain): add domain models and category rules`
- [x] Done
- [x] Approved

### Session 3: Scoring
- Goal: share, score with weight redistribution, groups, counts, ranking key.
- Files to touch: `src/llm_resume_screening/domain/scoring.py`,
  `tests/unit/llm_resume_screening/domain/scoring_test.py`.
- Steps: implement SPEC §4.3 (`CategoryCount` lives in `scoring.py`).
- Tests to write first (red):
  - every worked example in SPEC §4.3, compared with `pytest.approx`;
  - `category_share([])` is None; `[2,2]` → 1.0; `[0]` → 0.0; `[1]` → 0.5;
  - `compute_score` with all categories empty → `ValueError`;
  - each single non-empty category alone gets full weight (parametrized over `Category`);
  - group table from SPEC §4.3 (parametrized);
  - `count_by_category`: every key present, empty → `(0, 0)`, `[2,1,0]` → `met=1,total=3`;
  - `ranking_key`: sorting A/70, C/90, B/80, A/90, A/90 (position 2 vs 1) gives A90(pos1), A90(pos2), A70, B80,
    C90.
- Acceptance criteria: all SPEC §4.3 examples are tests and pass.
- Out of scope: rounding (done in results, block `backend`).
- Commit: `feature(scoring): add score, group and ranking calculations`
- [x] Done
- [x] Approved

### Session 4: Text cleaning and quote matching
- Goal: `clean_text`, `count_meaningful_chars`, `normalize_for_match`, `quote_exists`.
- Files to touch: `src/llm_resume_screening/text/__init__.py`, `text/cleaning.py`, `text/quotes.py`,
  `tests/unit/llm_resume_screening/text/cleaning_test.py`, `tests/unit/llm_resume_screening/text/quotes_test.py`.
- Steps: implement SPEC §5.2 and §5.3 in the listed order.
- Tests to write first (red):
  - one parametrized test per cleaning step (ligature `ﬁ` → `fi`, `\r\n`/`\r`, control and zero-width chars, soft
    hyphen, tabs and runs of spaces, line strip, 3+ newlines → 2, outer strip);
  - `C++`, `C#`, `.NET`, `Node.js` survive; idempotence on a mixed sample; empty string → empty string;
  - `count_meaningful_chars("  a b\n")` → 2;
  - `quote_exists`: exact match; differs only in whitespace/newlines → True; curly vs straight quotes and
    apostrophes → True; different case → False; one changed letter → False; empty or whitespace-only quote →
    False; quote longer than source → False; Cyrillic quote in Cyrillic source → True.
- Acceptance criteria: SPEC §5.2–5.3 behavior covered, 100% coverage.
- Out of scope: file reading.
- Commit: `feature(text): add text cleaning and quote matching`
- [x] Done
- [x] Approved

### Session 5: File text extraction
- Goal: `extract_text` for TXT, MD, PDF, DOCX with typed errors.
- Files to touch: `src/llm_resume_screening/text/extraction.py`, `tests/shared/factories/files.py`,
  `tests/unit/llm_resume_screening/text/extraction_test.py`, `tests/integration/extraction_parsers_test.py`.
- Steps:
  1. Factory helpers `pdf_bytes(text: str) -> bytes` (minimal hand-written one-page PDF, Helvetica, ASCII, correct
     xref offsets) and `docx_bytes(paragraphs: list[str], table_cells: list[str]) -> bytes` (python-docx into
     `BytesIO`). SPEC §13.
  2. Implement SPEC §5.1.
- Tests to write first (red):
  - unit (PDF and DOCX readers patched with `mocker.patch.object` on the module's imported names): size check runs
    before the extension check (`.exe` over the limit → `FileTooLargeError`); exactly `max_bytes` passes;
    unsupported extensions parametrized (`.exe`, `.doc`, `.rtf`, no extension); upper-case `.PDF` accepted;
    `.txt` UTF-8 with BOM; `.txt` cp1251 Cyrillic; `.md`; PDF page returning None → empty string part;
    encrypted PDF → `UnreadableFileError`; `PyPdfError` → `UnreadableFileError`; each DOCX error type →
    `UnreadableFileError`; every error carries its `code`.
  - integration (real pypdf and python-docx on factory bytes): PDF text round-trip contains the text; DOCX
    paragraphs then table cells in order; garbage bytes named `.pdf` and `.docx` → `UnreadableFileError`.
- Acceptance criteria: SPEC §5.1 order and error codes; integration tests pass without network.
- Out of scope: cleaning and length checks (done by callers).
- Commit: `feature(text): add text extraction from txt, md, pdf and docx`
- [x] Done
- [x] Approved

### Session 6: Integration pair tests for the core block
- Goal: raise integration-only coverage of `src` (CI `INTEGRATION_THRESHOLD`, 95% with branches) with real
  two-component tests from SPEC §13. After Session 5 it is 74%; the gaps are the function bodies of `scoring.py`,
  `cleaning.py`, `quotes.py`, the TXT/size/extension paths of `extraction.py` and `get_settings`.
- Files to touch: `tests/integration/settings_env_file_test.py`, `tests/integration/extraction_cleaning_test.py`,
  `tests/integration/cleaning_quotes_test.py`, `tests/integration/rules_scoring_test.py`,
  `tests/integration/extraction_parsers_test.py`, `tests/integration/conftest.py` (only if a fixture is shared).
  No `src/` changes: if a test reveals a defect, stop and report.
- Steps: each test runs both real components, no mocks. Data from factories (`SettingsFactory`, `pdf_bytes`,
  `docx_bytes`); `monkeypatch` for env and cwd. No network.
- Tests to write (these test already-written code, so "red" means: run once with the assertion deliberately
  inverted or before the test body exists, and record that it fails; say how in the report):
  - `settings_env_file_test.py`: `Settings()` reads `LLM_API_KEY` and an overridden value (e.g. `LLM_MODEL`) from
    a `.env` written in `tmp_path` (`monkeypatch.chdir`, the env var unset); an env var wins over the `.env` value;
    an invalid value in `.env` (`LLM_MAX_CONCURRENCY=0`) → `ValidationError`; `get_settings()` reads the `.env` and
    returns the same object twice (clear the cache before and after in a fixture).
  - `extraction_cleaning_test.py`: `clean_text(extract_text(...))` for a PDF (`pdf_bytes`) gives the text stripped;
    a DOCX with blank paragraphs and spaced table cells gives no 3+ newline runs and no doubled spaces; a `.txt`
    with BOM, `\r\n`, tabs, a zero-width char and a soft hyphen gives the clean expected string; a cp1251 Cyrillic
    `.txt` round-trips; `count_meaningful_chars` of the cleaned result equals the expected count (parametrize).
  - `cleaning_quotes_test.py`: a quote taken from the raw text (with `\r\n`, extra spaces, ligature `ﬁ`) is found in
    `clean_text(raw)` once the quote is cleaned too; curly quotes in the source vs straight in the quote → found;
    a quote whose word was split by a soft hyphen in the raw text is found after cleaning; a different-case quote
    is not found; an empty quote is not found.
  - `rules_scoring_test.py`: for three candidates built from rating lists, `compute_score`, `determine_group`,
    `count_by_category` and sorting by `ranking_key` together give the expected order, scores (`pytest.approx`)
    and counts; empty nice-to-have redistributes the real `CATEGORY_WEIGHTS`; all categories empty →
    `ValueError`.
  - `extraction_parsers_test.py` (extend): real PDF bytes over `max_bytes` → `FileTooLargeError` before parsing;
    real DOCX bytes named `.doc` → `UnsupportedFormatError`; undecodable bytes named `.txt` (e.g. `b"\x98"`) →
    `UnreadableFileError`.
- Acceptance criteria: `uv run pytest -m integration --cov=src --cov-branch` shows ≥95% total; unit coverage stays
  100%; no `src/` change; every new test exercises two real components.
- Out of scope: changing the CI workflow or thresholds; integration tests for later blocks.
- Commit: `test(integration): add core pair tests to reach integration coverage`
- [x] Done
- [x] Approved

### Session 7: Core PR review follow-ups
- Goal: apply the PR #2 review: a single file size limit in `.env`, `RequirementSource.MANUAL`, a comment on
  `Requirement.included`, `Rating` built on `RatingDraft`, and a `.env.example` sync check that also compares
  defaults. The SPEC is already updated (§2, §3.3, §4.1, §8.2, §8.4, §11.4, §13); follow it.
- Files to touch: `.streamlit/config.toml` (delete the file and the then-empty `.streamlit/` directory),
  `src/llm_resume_screening/domain/models.py`, `tests/unit/llm_resume_screening/domain/models_test.py`,
  `tests/unit/llm_resume_screening/config_test.py`, `tests/integration/settings_env_example_test.py` (new),
  `tests/integration/conftest.py`. `domain/rules.py`, `scoring.py`, `config.py` and `.env.example` do not change
  (category limits, weights and the 0/1/2 scale stay in code by decision).
- Steps:
  1. `RequirementSource`: replace `RECRUITER = "recruiter"` with `MANUAL = "manual"`. Nothing else in `src` or
     `tests` refers to it (check with a literal search for `RECRUITER` and `recruiter`, ignoring `__pycache__`).
  2. `Requirement.included`: add a trailing comment `# counted in limits and evaluated; see SPEC §4.1`.
  3. Define `RatingDraft` before `Rating` and change `Rating` to `class Rating(RatingDraft): resume_id: int` (no
     repeated fields). `RatingFactory` and `RatingDraftFactory` stay as they are.
  4. Delete `.streamlit/config.toml`.
  5. Move `test_env_example_keys_match_settings_fields` out of `tests/unit/llm_resume_screening/config_test.py`
     (it reads a real file, so it is not a unit test) into `tests/integration/settings_env_example_test.py`,
     unchanged in what it asserts but reading the file via a fixture. Add an `env_example_path` fixture to
     `tests/integration/conftest.py` returning `Path(__file__).resolve().parents[2] / ".env.example"` (no
     dependency on cwd).
  6. In the same new file add the defaults test: delete every `Settings` env var (`name.upper()` for each field of
     `Settings.model_fields`) with `monkeypatch.delenv(..., raising=False)`, then
     `Settings(_env_file=env_example_path)`; its `model_dump(exclude={"llm_api_key"})` equals that of
     `SettingsFactory.build()` (it uses the model defaults), and `llm_api_key.get_secret_value() == ""`. The env-var cleanup is a
     fixture in `tests/integration/conftest.py` (reuse or extend the existing `env_dir`/`SETTINGS_ENV_VARS` instead
     of duplicating it; extending `SETTINGS_ENV_VARS` to all fields is fine).
- Tests to write first (red):
  - `models_test.py` `test_enum_values`: the `(RequirementSource.RECRUITER, "recruiter")` case becomes
    `(RequirementSource.MANUAL, "manual")`; red with `AttributeError` before step 1. This changes an existing case
    because the requirement changed (SPEC §4.1).
  - `models_test.py`: `issubclass(Rating, RatingDraft)` and `Rating.model_fields.keys() ==
    RatingDraft.model_fields.keys() | {"resume_id"}` (one test); red before step 3.
  - `settings_env_example_test.py` defaults test: show it red by temporarily changing one default in a copy of
    `.env.example` written to `tmp_path` (or by inverting the assertion once), and say how in the report. The moved
    keys test passes on arrival (it is a move, not new behavior); record that.
  - No test for the deleted Streamlit config or the comment on `included` (no behavior).
- Acceptance criteria: `uv run pytest -m unit` 100% coverage of `src`; `uv run pytest -m integration --cov=src
  --cov-branch` stays ≥95%; no `RECRUITER`/`recruiter` left in `src`/`tests`; `.streamlit/` gone; no test case lost
  (the keys test only moved).
- Out of scope: category limits and weights in `.env`; the UI upload hint text (block `ui`).
- Commit: `refactor(domain): apply core review follow-ups`
- [x] Done
- [x] Approved

## llm

LLM client, schemas, prompts and the two validation loops. Branch `feat/resume-screening-prototype-llm`.

### Session 1: Length tolerance setting and rule
- Goal: `LENGTH_TOLERANCE_PERCENT` setting and `allowed_chars` (SPEC §3.1, §4.2).
- Files to touch: `src/llm_resume_screening/config.py`, `src/llm_resume_screening/domain/rules.py`,
  `.env.example`, `tests/unit/llm_resume_screening/config_test.py`,
  `tests/unit/llm_resume_screening/domain/rules_test.py`, `tests/shared/factories/` (only if `SettingsFactory`
  needs the field pinned; prefer the default).
- Steps: add `length_tolerance_percent: int = Field(5, ge=0, le=50)` after `max_explanation_chars`; add
  `allowed_chars(limit, tolerance_percent)` to `rules.py` with integer math (`limit * (100 + tolerance_percent) //
  100`), no float; add `LENGTH_TOLERANCE_PERCENT=5` with a one-line comment to `.env.example` after
  `MAX_EXPLANATION_CHARS`. Update the module docstring of `rules.py` only if it no longer describes the module.
- Tests to write first (red):
  - settings: default 5; `-1` and `51` → `ValidationError`; `0` and `50` accepted (extend the existing
    parametrized boundary tests, don't duplicate them);
  - `allowed_chars` parametrized: `(100, 5) → 105`, `(150, 5) → 157`, `(200, 5) → 210`, `(150, 0) → 150`,
    `(10, 50) → 15`, `(19, 5) → 19` (rounds down);
  - the existing `settings_env_example_test.py` stays green with the new key (run it; no edit expected).
- Acceptance criteria: `.env.example` and SPEC §3.1 list the same fields; unit coverage 100%.
- Out of scope: using the rule (Sessions 5, 6 and backend Session 3, 7).
- Commit: `feature(config): add length tolerance setting and rule`
- [x] Done
- [x] Approved

### Session 2: Client protocol, fake client and rate-limit wrapper
- Goal: `LlmRequest`, errors, `LlmProviderClient`, `FakeLlmClient`, `call_with_rate_limit`.
- Files to touch: `src/llm_resume_screening/llm/__init__.py`, `llm/client.py`, `llm/rate_limit.py`,
  `tests/shared/fake_llm.py`, `tests/unit/llm_resume_screening/llm/rate_limit_test.py`,
  `tests/unit/llm_resume_screening/llm/client_test.py`.
- Steps: implement SPEC §7.1 (protocol, errors, `call_with_rate_limit`) and `FakeLlmClient` per SPEC §13
  (raises when it runs out of responses with `AssertionError("FakeLlmClient: no responses left")`).
- Tests to write first (red):
  - `LlmRateLimitError.retry_after_seconds` stored; `LlmRequest` frozen;
  - `call_with_rate_limit` with a recording async `sleep` stub: success first time (no sleep); 429 then success
    (sleeps `retry_after`); 429 with None → sleeps the default; exactly `LLM_RATE_LIMIT_MAX_WAITS` 429s then
    success; one more → re-raises the last error; `LLM_RATE_LIMIT_MAX_WAITS=0` → raises at once;
    `LlmProviderError` propagates without sleeping.
- Acceptance criteria: no test sleeps for real; FakeLlmClient records requests in order.
- Out of scope: the OpenAI adapter.
- Commit: `feature(llm): add llm client protocol and rate-limit handling`
- [x] Done
- [x] Approved

### Session 3: OpenAI-compatible client
- Goal: `OpenAiCompatibleClient` with error mapping.
- Files to touch: `src/llm_resume_screening/llm/openai_client.py`,
  `tests/unit/llm_resume_screening/llm/openai_client_test.py`, `tests/integration/openai_client_sdk_test.py`.
- Steps: implement SPEC §7.1 adapter. Unit tests patch `AsyncOpenAI` creation / `chat.completions.create` with
  `mocker.patch.object`; integration tests use the real SDK with `httpx.AsyncClient(transport=httpx.MockTransport)`.
- Tests to write first (red):
  - unit: `model` property returns `LLM_MODEL`; `create` called with the exact kwargs from SPEC §7.1; content
    returned; `None` content → `LlmProviderError("empty response")`; empty `choices` → `LlmProviderError`;
    `RateLimitError` with `retry-after: 7`, missing header, `abc` header → 7.0 / None / None; other `APIError` →
    `LlmProviderError`.
  - integration (SPEC §13): request JSON body contains `response_format.json_schema.strict == true`,
    `reasoning_effort`, `max_completion_tokens`, the model and both messages; 429 → `LlmRateLimitError(7.0)`;
    500 → `LlmProviderError`; the SDK makes exactly one HTTP call (`max_retries=0`).
- Acceptance criteria: no real network; SDK API differences from the SPEC are reported, not worked around.
- Out of scope: retries on 429 (Session 2).
- Commit: `feature(llm): add openai-compatible llm client`
- [x] Done
- [x] Approved

### Session 4: Schemas and prompts
- Goal: JSON schemas, response models, problem kinds, prompt texts and builders.
- Files to touch: `src/llm_resume_screening/llm/schemas.py`, `llm/prompts.py`,
  `tests/unit/llm_resume_screening/llm/schemas_test.py`, `tests/unit/llm_resume_screening/llm/prompts_test.py`.
- Steps: implement SPEC §7.2 and §7.3 verbatim, including `ExtractionProblem`, `EvaluationProblem`,
  `RepairPromptItem` and the five builders with the exact signatures in SPEC §7.3. Builders take problem kinds and
  render the reason texts themselves.
- Tests to write first (red):
  - each schema equals the SPEC dict exactly; enum lists contain the given ids in order; every object has
    `additionalProperties: false` and all properties required (walk the dict);
  - response models: valid JSON parses; extra field, wrong enum, `rating: 3`, missing field → `ValidationError`;
  - prompts: system texts contain the configured limits; user messages match the SPEC layout exactly (snapshot
    strings in the test); `problems=None` vs given; non-ASCII text kept (`ensure_ascii=False`); every problem kind
    renders its reason text (parametrized over both enums);
  - reason texts and system prompts name the **base** limit, not `allowed_chars(...)` (e.g. with
    `MAX_QUOTE_CHARS=150` the text says `150`, never `157`);
  - reasons given out of order are rendered in enum declaration order; `problems` keys rendered in `requirements`
    order.
- Acceptance criteria: prompt texts identical to SPEC §7.3.
- Out of scope: validation loops.
- Commit: `feature(llm): add llm schemas and prompts`
- [x] Done
- [x] Approved

### Session 5: Requirement extraction with repair
- Goal: `extract_requirements` per SPEC §8.1.
- Files to touch: `src/llm_resume_screening/services/__init__.py`, `services/requirements_extractor.py`,
  `tests/unit/llm_resume_screening/services/requirements_extractor_test.py`.
- Steps: implement SPEC §8.1 steps 1–5, calling the LLM through `call_with_rate_limit`.
- Tests to write first (red), all with `FakeLlmClient` and `SettingsFactory`:
  - all valid → one call, every `quote_confirmed=True`, LLM order kept;
  - zero items → `[]`;
  - invalid JSON, then valid → two calls; invalid on every attempt → `ExtractionFailedError` after exactly
    `1 + retries` calls; `LLM_VALIDATION_RETRIES=0` → one call;
  - quote not found → repair request sent only for that item (check the request's schema enum and user text);
    fix valid → confirmed; still bad after all attempts → `quote_confirmed=False`, quote kept;
  - quote too long → reason `quote_too_long`, `quote_not_found` not reported for it;
  - text too long, never fixed → kept uncut; empty text never fixed → item dropped;
  - length tolerance boundaries (default 5%): text of exactly `allowed_chars(MAX_REQUIREMENT_CHARS, 5)` chars and
    a quote of exactly `allowed_chars(MAX_QUOTE_CHARS, 5)` chars accepted with no repair; one char more →
    `text_invalid` / `quote_too_long`; with `LENGTH_TOLERANCE_PERCENT=0` the base limit is the boundary;
  - several problems on one item → all reasons in the request;
  - invalid repair response consumes an attempt and changes nothing;
  - duplicate and unknown ids in fixes ignored; item without a fix keeps its problems;
  - a fix keeps the original category;
  - `LlmProviderError` propagates.
- Acceptance criteria: attempts are shared between extraction and repair as SPEC §8.1 says; nothing is cut.
- Out of scope: category limits and storage.
- Commit: `feature(extraction): add requirement extraction with repair retries`
- [x] Done
- [x] Approved

### Session 6: Resume evaluation with partial retries
- Goal: `evaluate_resume` per SPEC §8.4.
- Files to touch: `src/llm_resume_screening/services/resume_evaluator.py`,
  `tests/unit/llm_resume_screening/services/resume_evaluator_test.py`.
- Steps: implement SPEC §8.4 including the id mapping (SPEC §7.3, last paragraph).
- Tests to write first (red), with `FakeLlmClient`:
  - all valid first time → one call, drafts mapped back to requirement ids, rating 0 → quote None and
    `evidence_confirmed=True`;
  - requirements are sent ordered by category then position;
  - each problem kind alone (parametrized: missing, quote_missing, quote_too_long, quote_not_found,
    explanation empty, explanation too long) → retry only for that id, with the reason in the request;
  - quote problem never fixed → accepted with `evidence_confirmed=False`, quote as returned;
  - `missing` or `explanation_invalid` never fixed → `EvaluationFailedError` with the SPEC message;
  - structurally invalid every attempt → `EvaluationFailedError`;
  - rating 0 with a non-null quote → quote set to None;
  - duplicate ids → first wins; unknown ids ignored;
  - explanation of exactly `allowed_chars(MAX_EXPLANATION_CHARS, LENGTH_TOLERANCE_PERCENT)` chars accepted, one
    more rejected (boundary); same for the quote with `MAX_QUOTE_CHARS`; a length between the base limit and the
    allowed one is accepted with `evidence_confirmed=True`; with `LENGTH_TOLERANCE_PERCENT=0` the base limit is
    the boundary;
  - `LlmRateLimitError` after waits and `LlmProviderError` → `EvaluationFailedError` with the SPEC messages.
- Acceptance criteria: no text is cut; attempts shared between full and partial requests.
- Out of scope: storage and runner.
- Commit: `feature(evaluation): add resume evaluation with partial retries`
- [x] Done
- [x] Approved

### Session 7: Integration pair tests for the llm block
- Goal: keep integration-only coverage of `src` (CI `INTEGRATION_THRESHOLD`, 95% with branches) with real
  two-component tests from SPEC §13. Apart from `openai_client_sdk_test.py` (Session 3), the integration run does
  not cover `rate_limit.py`,
  `prompts.py`, `schemas.py`, `requirements_extractor.py`, `resume_evaluator.py` or the function body of
  `allowed_chars`.
- Files to touch: `tests/integration/requirements_extractor_llm_test.py`,
  `tests/integration/resume_evaluator_llm_test.py`, `tests/integration/conftest.py` (only if a fixture is shared).
  No `src/` changes: if a test reveals a defect, stop and report.
- Steps: each test calls the service with the real `llm` package (prompts, schemas, response models,
  `call_with_rate_limit`), the real `quote_exists` and `allowed_chars`, `FakeLlmClient` as the provider and a
  recording async `sleep`. Data from factories (`SettingsFactory`, `RequirementFactory`). Assert on the returned
  values **and** on the `LlmRequest`s recorded by `FakeLlmClient` (system text, user text, `schema_name`, schema
  enum). No network, no real sleep.
- Tests to write (these test already-written code, so "red" means: run once with the assertion deliberately
  inverted or before the test body exists, and record that it fails; say how in the report):
  - `requirements_extractor_llm_test.py`: a happy extraction with Cyrillic vacancy text and quotes → items
    confirmed, the request's system text equals `build_extraction_system(settings)` and its schema is the
    extraction schema; a quote-not-found item → a repair request whose schema enum is exactly that item's `R<n>`
    and whose user text names the reason, then a valid fix → confirmed; a 429 (`LlmRateLimitError(3.0)`) then a
    valid response → `sleep` recorded `[3.0]` and the result is valid; invalid JSON on every attempt →
    `ExtractionFailedError`; text and quote at the tolerance boundary (exactly allowed → accepted, one more →
    repair requested, the reason text naming the base limit).
  - `resume_evaluator_llm_test.py`: requirements from three categories in mixed positions → the request lists them
    as `R1..Rn` by category then position and drafts map back to the requirement ids; a missing rating then a fix
    → second request covers only that id with the `no rating given` reason; a quote never found → accepted with
    `evidence_confirmed=False`; explanation at the tolerance boundary (exactly allowed → accepted, one more →
    retried); rate limit after all waits and provider error → `EvaluationFailedError` with the SPEC messages.
- Acceptance criteria: `uv run pytest -m integration --cov=src --cov-branch` shows ≥95% total; unit coverage stays
  100%; no `src/` change; every new test exercises two real components.
- Out of scope: changing the CI workflow or thresholds; integration tests for the backend block.
- Commit: `test(integration): add llm block pair tests`
- [x] Done
- [x] Approved

The following sessions (8–10) are follow-ups from the user's review of Sessions 1–7. They follow the updated SPEC
§2, §2.1, §3.1, §3.3, §7.1, §7.2, §7.3, §8.1, §8.4 and §13. Every session keeps unit coverage at 100% and
integration coverage at ≥95% (update the pair tests it breaks in the same commit). Never weaken an existing test:
when a requirement changed, update the test to the new rule and name it in the report.

### Session 8: Per-task LLM profiles and rate-limit cap
- Goal: replace the single `LLM_*` settings with full `EXTRACTION_LLM_*` and `EVALUATION_LLM_*` sets, add
  `LlmProfile`, and cap one rate-limit wait (SPEC §3.1, §7.1).
- Files to touch: `src/llm_resume_screening/config.py`, `.env.example`, `src/llm_resume_screening/llm/rate_limit.py`,
  `src/llm_resume_screening/llm/openai_client.py`, `src/llm_resume_screening/services/requirements_extractor.py`,
  `src/llm_resume_screening/services/resume_evaluator.py`, `tests/shared/factories/settings.py`,
  `tests/shared/factories/llm.py`, `tests/unit/llm_resume_screening/config_test.py`,
  `tests/unit/llm_resume_screening/llm/rate_limit_test.py`, `tests/unit/llm_resume_screening/llm/openai_client_test.py`,
  `tests/unit/llm_resume_screening/services/requirements_extractor_test.py`,
  `tests/unit/llm_resume_screening/services/resume_evaluator_test.py`, `tests/integration/conftest.py`,
  `tests/integration/settings_env_file_test.py`, `tests/integration/settings_env_example_test.py`,
  `tests/integration/openai_client_sdk_test.py`, `tests/integration/requirements_extractor_llm_test.py`,
  `tests/integration/resume_evaluator_llm_test.py`.
- Steps:
  1. `config.py`: remove `llm_base_url`, `llm_api_key`, `llm_model`, `llm_reasoning_effort`,
     `llm_max_output_tokens`, `llm_timeout_seconds`, `llm_max_concurrency`, `llm_validation_retries`,
     `llm_rate_limit_max_waits`, `llm_rate_limit_default_wait_seconds`. Add, in this order, the ten
     `extraction_llm_*` fields, then the ten `evaluation_llm_*` fields, then `evaluation_llm_max_concurrency`, with
     the types, constraints and defaults of SPEC §3.1 (`*_max_output_tokens` 4096 extraction, 8192 evaluation;
     `*_rate_limit_max_waits` 3; `*_rate_limit_default_wait_seconds` 10; `*_rate_limit_max_wait_seconds`
     `Field(10, gt=0)`). The ten suffixes, in order: `base_url`, `api_key`, `model`, `reasoning_effort`,
     `max_output_tokens`, `timeout_seconds`, `validation_retries`, `rate_limit_max_waits`,
     `rate_limit_default_wait_seconds`, `rate_limit_max_wait_seconds`. Add `LlmProfile` (frozen, fields as SPEC
     §3.1) and the properties `extraction_llm` / `evaluation_llm`, both built by one private helper
     `_llm_profile(self, prefix: str) -> LlmProfile` that reads `getattr(self, f"{prefix}_{name}")` for every
     `LlmProfile` field (no copy-pasted field lists).
  2. `.env.example`: replace the `LLM_*` block with the `EXTRACTION_LLM_*` block, then the `EVALUATION_LLM_*`
     block, then `EVALUATION_LLM_MAX_CONCURRENCY`, each line with a one-line comment as today; both API keys empty.
     The `*_MAX_OUTPUT_TOKENS` comments say "start value, tune on real calls". Update the header line to
     "Copy to .env and set EXTRACTION_LLM_API_KEY and EVALUATION_LLM_API_KEY. …" (rest unchanged).
  3. `llm/rate_limit.py`: `call_with_rate_limit(client, request, profile: LlmProfile, sleep=asyncio.sleep)` with
     the three rules of SPEC §7.1 in this order: retry hint over the cap → re-raise at once; waits used up →
     re-raise; else wait and retry.
  4. `llm/openai_client.py`: `OpenAiCompatibleClient(profile: LlmProfile, http_client: httpx.AsyncClient | None =
     None)`; every value comes from the profile; `model` returns `profile.model`. No other change (httpx2 and the
     finish reason come in Session 9).
  5. Services: `extract_requirements` reads `profile = settings.extraction_llm` and `evaluate_resume` reads
     `profile = settings.evaluation_llm` once at the start; attempts from `profile.validation_retries`; pass
     `profile` to `call_with_rate_limit`. Signatures of the two service functions do not change.
  6. Factories: `SettingsFactory` sets `extraction_llm_api_key = "test-key"` and `evaluation_llm_api_key =
     "test-key"` (replacing `llm_api_key`). Add `LlmProfileFactory` to `tests/shared/factories/llm.py`: a
     `ModelFactory[LlmProfile]` whose `build()` defaults equal `SettingsFactory.build().extraction_llm` (set each
     field explicitly to the SPEC default; `api_key = "test-key"`), used by the rate-limit and client tests.
  7. Update every test that used the old field names to the new ones (same assertions, new names). The
     integration `settings` fixture pins `extraction_llm_*` and `evaluation_llm_*` validation retries, waits and
     default wait to the values it pins today, and `*_rate_limit_max_wait_seconds=30` so its existing 30 s waits
     stay valid.
- Tests to write first (red):
  - config: defaults of all 21 new fields (extend the `DEFAULTS` dict); invalid values for one field of each kind
    per prefix (parametrize over both prefixes: `max_output_tokens=255`, `timeout_seconds=0`,
    `validation_retries=-1`, `rate_limit_max_waits=-1`, `rate_limit_default_wait_seconds=0`,
    `rate_limit_max_wait_seconds=0`, `reasoning_effort="extreme"`) and `evaluation_llm_max_concurrency=0`;
    boundary accepts (`max_output_tokens=256`, `validation_retries=0`, `rate_limit_max_waits=0`); a missing
    `EXTRACTION_LLM_API_KEY` or `EVALUATION_LLM_API_KEY` → `ValidationError` (parametrized); the old `LLM_MODEL`
    env var is ignored; `extraction_llm` and `evaluation_llm` return `LlmProfile`s holding their own prefix's
    values when the two sets differ (every field), and the profile is frozen.
  - rate limit (`LlmProfileFactory`): existing cases keep passing with the profile; new: `retry_after_seconds`
    above `rate_limit_max_wait_seconds` → raises at once, no sleep, one call; exactly equal → waits; `None` hint →
    default wait even when the default is above the cap (the cap applies to the provider's hint only).
  - openai client: constructor and `create` kwargs come from the profile (`max_completion_tokens` =
    `profile.max_output_tokens`, `model` property = `profile.model`).
  - services: with different extraction and evaluation profiles in one `Settings`, extraction uses only
    `extraction_llm_validation_retries` (calls = 1 + that value) and evaluation only
    `evaluation_llm_validation_retries`; each service's rate-limit waits use its own profile.
  - integration: `settings_env_file_test.py` reads both API keys and an overridden `EXTRACTION_LLM_MODEL` from
    `.env`, an invalid `EVALUATION_LLM_MAX_CONCURRENCY=0` → `ValidationError`; `settings_env_example_test.py`
    passes with both keys empty (adjust only the excluded field names).
- Acceptance criteria: no `llm_*` field or `LLM_*` env var (without a task prefix) remains in `src/`, `tests/` or
  `.env.example`; `.env.example` keys equal the `Settings` fields; gates green with unit 100% and integration ≥95%.
- Out of scope: httpx2 and finish reasons (Session 9); behaviour changes in the services (Session 10); backend code.
- Commit: `refactor(config): split llm settings into extraction and evaluation profiles`
- [x] Done
- [x] Approved

### Session 9: OpenAI client on httpx2 with finish-reason checks
- Goal: type the client against `httpx2` and never ignore a finish reason (SPEC §2.1, §7.1).
- Files to touch: `pyproject.toml` and `uv.lock` (via `uv add httpx2`), `src/llm_resume_screening/llm/openai_client.py`,
  `tests/unit/llm_resume_screening/llm/openai_client_test.py`, `tests/integration/openai_client_sdk_test.py`.
- Steps:
  1. `uv add httpx2` (keep `httpx`; it is still needed by the backend and UI blocks). Use the version constraint
     uv writes; report it.
  2. `openai_client.py`: `import httpx2`; `http_client: httpx2.AsyncClient | None = None`; remove the
     `# type: ignore[arg-type]`. Implement result handling steps 1–4 of SPEC §7.1 in that order, with module
     constants for the messages (`EMPTY_RESPONSE` exists; add `CUT_RESPONSE = "response was cut by the output
     token limit"` and `UNFINISHED_RESPONSE = "response did not finish normally: {finish_reason}"`).
  3. Tests: build SDK exceptions and transports with `httpx2` (`httpx2.Response`, `httpx2.Request`,
     `httpx2.AsyncClient(transport=httpx2.MockTransport(...))`); remove the three `# type: ignore[arg-type]` in
     `openai_client_test.py`. If mypy still rejects a line, stop and report instead of adding an ignore.
- Tests to write first (red):
  - unit: `finish_reason="length"` → `LlmProviderError(CUT_RESPONSE)` even when content is present;
    `"content_filter"` and `"tool_calls"` (parametrized) → `LlmProviderError` with the formatted
    `UNFINISHED_RESPONSE`; `"stop"` with content → content returned; no `choices` → `EMPTY_RESPONSE`; `"stop"`
    with `None` or `""` content → `EMPTY_RESPONSE`; the existing error-mapping tests keep passing.
  - integration (real SDK over `httpx2.MockTransport`): a 200 body with `finish_reason: "length"` →
    `LlmProviderError(CUT_RESPONSE)` after exactly one HTTP call; the existing three tests now run on `httpx2`.
- Acceptance criteria: no `type: ignore` left in `openai_client.py` or its tests; no `import httpx` in those files;
  gates green with unit 100% and integration ≥95%.
- Out of scope: retrying cut responses with more tokens (tuning is SPEC §1.2 item 12).
- Commit: `feature(llm): use httpx2 and check finish reasons in openai client`
- [x] Done
- [x] Approved

### Session 10: Review follow-ups in extraction and evaluation
- Goal: SPEC §8.1 step 4 (empty quote → None) and SPEC §8.4 steps 2–5 (fall back to the last item; an
  over-long explanation is accepted, only an empty one or no rating is fatal).
- Files to touch: `src/llm_resume_screening/services/requirements_extractor.py`,
  `src/llm_resume_screening/services/resume_evaluator.py`,
  `tests/unit/llm_resume_screening/services/requirements_extractor_test.py`,
  `tests/unit/llm_resume_screening/services/resume_evaluator_test.py`,
  `tests/integration/requirements_extractor_llm_test.py`, `tests/integration/resume_evaluator_llm_test.py`.
- Steps:
  1. Extractor: `ExtractedRequirement.quote: str | None`; in `_finalize`, a quote that is `""` (it is already
     stripped) becomes `None`. Nothing else changes.
  2. Evaluator: the final decision uses only `last_item` (never cleared) and is made per still-pending id after
     the loop: no `last_item` → fatal; `last_item.explanation == ""` → fatal; otherwise accepted with
     `evidence_confirmed = not` (any quote problem of `last_item`, re-classified with `_classify`), quote `None`
     when empty or rating 0. Remove the dependency on the last attempt's `problems` for this decision (`problems`
     still feeds the next request's reasons). Keep the error messages unchanged.
- Tests to write first (red):
  - extractor: quote `" "` never fixed → `quote=None`, `quote_confirmed=False`; quote `" "` fixed by a repair →
    confirmed with the fixed quote; a non-empty unconfirmed quote is still kept as returned.
  - evaluator:
    - an id rated with a quote problem, then missing from the last response → accepted from the earlier item with
      `evidence_confirmed=False` (this replaces the Session 6 test that expected `EvaluationFailedError`; say so in
      the report);
    - an id rated with only a too-long explanation, then missing → accepted with `evidence_confirmed=True` and the
      long explanation uncut;
    - an id with an empty explanation, then missing → `EvaluationFailedError`;
    - an id never rated in any response → `EvaluationFailedError`;
    - too-long explanation never fixed → accepted uncut (replaces the Session 6 expectation of failure; say so);
      empty explanation never fixed → `EvaluationFailedError`;
    - too-long explanation and a quote problem together, never fixed → accepted, `evidence_confirmed=False`;
    - the last response structurally invalid after an earlier quote-problem item → accepted from the earlier item;
    - quote `" "` with rating 1 never fixed → accepted with `quote=None`, `evidence_confirmed=False`.
  - integration: one evaluator pair test for the fallback to the earlier item and one for the accepted long
    explanation; one extractor pair test for the empty quote → `None`.
- Acceptance criteria: SPEC §8.1 and §8.4 match the code line by line; every changed Session 5–7 test is listed in
  the report with the old and the new expectation; gates green with unit 100% and integration ≥95%.
- Out of scope: storage of `quote=None` (backend block, `Requirement.quote` already allows None).
- Commit: `fix(evaluation): keep earlier ratings and accept long explanations after retries`
- [x] Done
- [x] Approved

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
  - `api/errors.py` handler returns the SPEC body shape.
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
    PROCESSING resume to PENDING; `is_running` true while running and false after; `wait` without a task returns.
  - integration (real Repository, FakeLlmClient): 3 resumes all reach DONE with stored ratings; a resume added
    while running is evaluated; one failing resume does not stop the others.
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
    `LlmProviderError` → 502 `llm_failed`; `LlmRateLimitError` → 503 `llm_rate_limited`; `text_too_long` flag in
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
  replace dialog with CSV download; save triggers extraction.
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
  approved view is read-only with the notice.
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
- Tests to write first (red): table columns and group labels; `x/y` and `–` for empty categories; ⚠ blank when 0;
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
