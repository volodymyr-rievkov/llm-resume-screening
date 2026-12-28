# SPEC: Resume screening prototype, part `ui`

Streamlit frontend and the sample data script (sections 11–12). Read [`SPEC.md`](SPEC.md) first: it holds the scope and the index of parts; section numbers are global.

> **Superseded.** The Streamlit frontend was dropped; a React UI will replace it and get its own spec. Section 11 is
> kept as background only and does not follow later API changes: section 10 is the only source for the API.

## 11. Frontend (Streamlit)

### 11.1 `ApiClient` (`ui/api_client.py`)

`class ApiClient(http: httpx.Client)`; one method per endpoint in section 10, returning plain pydantic models
defined in the same module (mirrors of the API responses; the UI does not import backend modules).
`class ApiError(Exception)` with `status_code`, `code`, `message`, raised for any non-2xx response. `ui/app.py`
builds `httpx.Client(base_url=UiSettings().API_BASE_URL, timeout=180)`.

### 11.2 Session (`ui/views/session.py`)

- Read `st.query_params.get("session")`. Missing, or `get_session` → 404: create a session and set the query param.
- Sidebar: session id (first 8 chars), resume count, `st.warning("Resume text is sent to the LLM provider without
  masking. Use test data only.")`, and "Clear session". It opens
  an `st.dialog` "Delete all data of this session?" with Delete / Cancel; Delete calls the API, creates a new
  session and reruns.
- Main area: `st.tabs(["1. Vacancy", "2. Requirements", "3. Resumes", "4. Results"])`.

### 11.3 Vacancy (`ui/views/vacancy.py`)

- Two inputs: a text area and `st.file_uploader(type=["txt", "md", "pdf", "docx"])` with caption "Text-based files
  only: TXT, MD, PDF, DOCX up to 5 MB. Scanned PDFs and images are not supported."
- File → `extract`; `ApiError` shown with `st.error(message)`. Over-limit text is cut (section 6) with `st.warning`.
- "Save vacancy": `PUT vacancy`. If it answers `changed=false` (same text), `st.info("Vacancy unchanged.")` and
  nothing else. If it answers `vacancy_exists`, a dialog warns that requirements, resumes and results will be
  deleted, with a "Download results CSV" button, Replace (repeats with `replace=true`) and Cancel. After a stored
  vacancy (`changed=true`), `requirements/extract`.

### 11.4 Requirements (`ui/views/requirements.py`)

- One section per category with "included / limit", then a "Not included" section.
- Before approval, when no included requirement is critical, an info notice above the list: "The vacancy marks
  nothing as mandatory. Mark the requirements a candidate can't do without as critical; until then candidates are
  ranked by score only." (With no critical ratings every candidate gets the top group, 4.3.) Extraction gives no
  critical items unless the vacancy marks them (7.3, 7.4).
- Each requirement row: text, quote (or "manual"), badge `LLM` or `Manual`, ⚠ "Quote not found in vacancy"
  when `quote_confirmed is False`, ⚠ "Text is longer than the limit, consider shortening it" when `text_too_long`. Before
  approval: an expander with text input, category select, Included checkbox, Save and Delete.
- An "Add requirement" form (category, text).
- "Approve requirements", disabled when no requirement is included (`text_too_long` does not disable it). Its
  caption: "Requirements cannot be edited after approval." When approved: the list is read-only with the notice
  "Approved. To change requirements, extract them again or set a new vacancy."
- "Re-extract requirements" button: before approval it calls `requirements/extract`. When approved, it first
  opens a dialog: "All scores will be lost and every resume will be evaluated again from scratch.", with a
  "Download results CSV" button, Re-extract (calls `requirements/extract` with `replace=true`) and Cancel.

### 11.5 Resumes (`ui/views/resumes.py`)

- Multi-file uploader (same types and caption) and an "Add files" button. Each file: `extract` → cut with warning if
  needed → `add_resume`. Per-file outcome lines: added / skipped as duplicate / rejected with the API message.
- Table: filename, characters, status, error. Per resume: "Preview" (expander; loads `/text` on open and
  shows it with the caption "This exact text is sent to the model."), "Delete", and "Retry" when failed.
- "Evaluate" button, disabled until requirements are approved or when nothing is pending. While running, an
  `@st.fragment(run_every=UI_POLL_SECONDS)` shows `st.progress((done + failed) / total)` and counts.

### 11.6 Results (`ui/views/results.py`)

- Fetch `results` once per change of the evaluation counts; keep in `st.session_state`.
- Ranked table: Rank, Resume, Model (the candidate's `model`), Group (labels: `All critical met`, `Review: critical partly met`,
  `Critical not found`), Score (2 decimals), Critical `x/y`, Must `x/y`, Nice `x/y` (`–` when total is 0),
  ⚠ unconfirmed count (blank when 0). Caption: "Scores rank candidates; the recruiter makes the decision."
- `st.selectbox` of candidates → details table: Category, Requirement, Rating, Explanation, Quote, and the flag
  "Couldn't confirm evidence with quote" when `evidence_confirmed` is False.
- "Not evaluated" table: Resume, Status, Error.
- `st.download_button("Download CSV", …)` with the bytes of `results.csv`.

## 12. Sample data script

`scripts/export_samples.py` with PEP 723 inline metadata (`dependencies = ["pyarrow"]`), run as
`uv run scripts/export_samples.py --data-dir <dir with cv_en.parquet, job_en.parquet> --keyword Python --count 20
--seed 42`. Picks one vacancy with that `Primary Keyword` and 1,000–8,000 chars of `Long Description`, then
`count - 5` CVs with the keyword and 5 with other keywords, randomly with the seed; writes `samples/vacancy.txt` and
`samples/cv_01.txt` …. Not covered by tests; add `"scripts/*" = ["INP001", "T201"]` to ruff per-file-ignores.

