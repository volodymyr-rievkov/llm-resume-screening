# SPEC: Resume screening prototype

Status: draft for review. Source: `Spec LLM-assisted resume screening.md` (the "product spec", sections cited as §N).
This document fixes every design decision for the prototype; the executor makes none.

## 1. Goal and scope

An end-to-end prototype: vacancy → LLM-extracted requirements → recruiter reviews and edits → resumes are uploaded
and cleaned → one LLM evaluation per resume → code validates quotes and computes scores → ranked list, candidate
details, CSV export.

Principles kept from the product spec: the LLM judges evidence and code calculates scores; every rating 1–2 carries a
verbatim quote checked by code; LLM output that breaks a length limit is repaired by retry, never cut; no candidate
is removed automatically; quotes stay in their source language, UI and explanations are in English.

**Data constraint:** personal-data masking is deferred (1.2). The prototype sends resume text unmasked to the LLM
provider and is for public test data only (the Djinni dataset). The UI says so.

### 1.1 In scope

| # | Feature | Section |
|---|---|---|
| 1 | Vacancy from pasted text or a file; LLM extracts requirements; quotes checked against the vacancy; repair retries for failed items | 7, 8.1 |
| 2 | Recruiter adds, edits, deletes, reorders and re-categorizes requirements at any time (the order decides which are evaluated); only missing ratings are requested from the LLM again; a re-extraction or a new vacancy (both confirmed) resets the ratings and keeps the resumes | 8.2, 8.5 |
| 3 | Resume upload (TXT, MD, PDF, DOCX): size/char limits, shortened only when the user agrees, reject empty, skip duplicates; preview of the exact text sent to the LLM | 6, 8.3 |
| 4 | One LLM request per resume; structure, length and quote validation; up to 2 retries for failed items only | 7, 8.4 |
| 5 | Scores, groups A/B/C, per-category counts, ranked list, candidate details, CSV export | 4.3, 8.6, 8.7 |
| 6 | Sessions in SQLite, 1-day sliding TTL, "New screening" with confirmation, visible time left | 9.3, 11.4 |
| 7 | Async evaluation with a concurrency limit, progress bar, evaluation of pending and failed resumes with one action, re-evaluation of everything, basic 429 handling | 7.1, 8.5 |

### 1.2 Deferred (post-prototype)

Each item needs its own spec later.

1. Preliminary match (§5): keyword hit W + semantic rank S, processing order, matched terms and closest fragments,
   keyword-only fallback.
2. Requirement synonyms (§3); used by item 1.
3. Selection (§6): analyze top N by default, per-candidate "Analyze", "Analyze all" with warning. The prototype
   evaluates every resume.
4. Quote relevance check (§6): keyword + semantic similarity between a quote and its requirement, "weak match"
   flag, for both vacancy quotes and resume quotes. Threshold to be tuned.
5. Rating cache: delivered for one session (stored ratings are reused, score-only recalculation, 8.2 and 8.5).
   Deferred: reuse across sessions, by resume text, requirement text and model (§6).
6. Editing requirements after evaluation (§3): delivered, 8.2.
7. Manual rating override by the recruiter, keeping the original (§7).
8. Personal-data masking before sending (§6), as one feature: emails; URLs, including bare links such as
   `linkedin.com/in/…` without matching tech terms like `Node.js/Express`; phones in international and national
   formats (how to choose the region is open: national numbers need one, and a wrong region masks date ranges);
   names, dates of birth, age, gender (approach open, e.g. NER such as GLiNER); the preview then shows the masked
   text.
9. Rate-limit pause in the UI and a resumable queue (§8).
10. A message when a resume exceeds the model's context window (§8).
11. A separate list of not-analyzed candidates ordered by preliminary score (§7); depends on 1 and 3.
12. Tuning the per-task LLM values on real provider calls: delivered, values in 3.1, measurements in 7.4.
13. Logging: the project has no logging yet. At least log the raw provider error (7.1 keeps it as `__cause__` of
    the `LlmProviderError`) for operators, since the user only sees a fixed message.
14. Upload size before parsing: the multipart parser writes the whole request body to a temporary file before
    `/files/text` sees it, so the 413 for a file over `MAX_FILE_BYTES` comes after the upload is stored. Reject early
    by `Content-Length` and a streaming body limit (a middleware) before exposing the server beyond local use.
15. CPU-bound PDFs: the unpacking limit (5.1) bounds memory, but a crafted PDF can still keep a worker thread busy
    (e.g. many pages drawing one stream that yields no text). Add a time limit for the extraction (a page limit
    for files was dropped, see below).
16. Duplicate requirements: the extraction sometimes returns the same requirement twice, in one category or in two,
    although the prompt (7.3) asks to list each once; nothing in the code checks it. A duplicate takes a category slot
    and counts twice in the score; in the prototype the recruiter excludes or deletes it. Decided: the full system
    detects duplicates with a semantic check. Open there: whether to merge the items or only flag them.
17. Rating quality, found in the real calls of 7.4:
    - The extraction shortens lists: "SQL, NoSQL, search engines, …" became "various data storage technologies", and
      the evaluation, which sees only that text, gave 2 for SQL databases alone. Open: keep the list in the requirement
      text (preferred: the recruiter sees and edits exactly what is rated) or send the vacancy quote to the evaluation too.
    - Years of experience are summed inaccurately from dates (about 2.6 years accepted as "3+").
    - Ratings vary between runs (2 of 32 in a repeat). Open: whether `temperature=0` reduces it.

Dropped: flags for results from mixed models (§9); recruiter-added masks (§6); a page limit for files (§4).

## Parts

Sections 2–13 live in their own files in this directory; section numbers are global, so "7.1" is in `llm.md`.
Read this file first, then the part files a task cites.

| Part | File | Sections |
|---|---|---|
| `core` | [`core.md`](core.md) | 2 Architecture, 3 Configuration, 4 Domain, 5 Text processing, 6 Limits and validation summary |
| `llm` | [`llm.md`](llm.md) | 7 LLM |
| `backend` | [`backend.md`](backend.md) | 8 Services, 9 Storage, 10 HTTP API |
| `ui` | [`ui.md`](ui.md) | 11 Frontend (React), 12 Running the services. Visual reference: [`ui-mockup.html`](ui-mockup.html) |
| `testing` | [`testing.md`](testing.md) | 13 Testing |

## 14. Acceptance criteria

1. The full flow works through the UI against the API with Groq: vacancy → requirements → resumes →
   evaluation → ranked list → details → CSV.
2. Every quote shown without a flag exists in its source by `quote_exists`.
3. Every stored rating set came from a response that passed 7.2 parsing; unconfirmed quotes are flagged, never
   silently accepted.
4. No LLM-produced text is cut: requirement text, quote and explanation are stored as returned or repaired.
5. The preview shows the exact text sent to the LLM; the UI warns that it is not masked.
6. Over-limit files are shortened only when the user asks for it, and the shortened resume is marked; the API rejects
   over-limit text.
7. Session data survives an API restart; an expired session is deleted; "New screening" removes all its data.
8. `uv run pre-commit run --all-files`, `uv run pytest -m unit`, `uv run pytest -m integration` pass, and so do the
   frontend checks (11.10); coverage meets the CI thresholds.
