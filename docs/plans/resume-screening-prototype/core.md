# PLAN: Resume screening prototype, block `core`

> **Completed: every session is done and approved.** This file is history, not a source of truth. The current state is in
> [the spec](../../specs/resume-screening-prototype/SPEC.md); sections, texts and names cited here are those of the time of the work and may have changed since.
> What was suggested or deferred along the way is in the [backlog](../../specs/backlog/SPEC.md).

Part of `docs/plans/resume-screening-prototype/PLAN.md`: its "How to execute" rules and session report apply.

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
