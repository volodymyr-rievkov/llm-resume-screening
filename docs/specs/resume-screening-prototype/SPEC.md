# SPEC: Resume screening prototype

The current behaviour, contracts and design decisions of the application. What is not built yet, known limitations and
technical debt are in the [backlog](../backlog/SPEC.md).

## 1. Goal and scope

An end-to-end prototype: vacancy → LLM-extracted requirements → recruiter reviews and edits → resumes are uploaded
and cleaned → one LLM evaluation per resume → code validates quotes and computes scores → ranked list, candidate
details, CSV export.

Principles:

- The LLM judges evidence, code calculates scores.
- Every rating of 1 or 2 carries a verbatim quote that code checks against the source.
- LLM output that breaks a length limit is repaired by a retry, never cut.
- No candidate is removed automatically; the recruiter decides.
- Quotes stay in the language of their source; the UI, requirements and explanations are in English.

**Data constraint:** resume text goes to the LLM provider unmasked, so the prototype is for public test data only (the
Djinni dataset). The UI says so.

### 1.1 Features

| # | Feature | Section |
|---|---|---|
| 1 | Vacancy from pasted text or a file; LLM extracts requirements; quotes checked against the vacancy; repair retries for failed items | 7, 8.1 |
| 2 | Recruiter adds, edits, deletes, reorders and re-categorizes requirements at any time (the order decides which are evaluated); only missing ratings are requested from the LLM again; a re-extraction or a new vacancy (both confirmed) resets the ratings and keeps the resumes | 8.2, 8.5 |
| 3 | Resume upload (TXT, MD, PDF, DOCX): size/char limits, shortened only when the user agrees, reject empty, skip duplicates; preview of the exact text sent to the LLM | 6, 8.3 |
| 4 | One LLM request per resume; structure, length and quote validation; retries for failed items only | 7, 8.4 |
| 5 | Scores, groups by critical requirements, per-category counts, ranked list, candidate details, CSV export | 4.3, 8.6, 8.7 |
| 6 | Sessions in SQLite with a sliding time to live, "New screening" with confirmation, visible time left | 9.3, 11.4 |
| 7 | Async evaluation with a concurrency limit, progress bar, evaluation of pending and failed resumes with one action, re-evaluation of everything, retries on rate limits | 7.1, 8.5 |

## Parts

Sections 2–13 live in their own files in this directory; section numbers are global, so "7.1" is in `llm.md`. Code
comments cite these numbers: keep them stable. Read this file first, then the part files a task needs.

| Part | File | Sections |
|---|---|---|
| `core` | [`core.md`](core.md) | 2 Architecture, 3 Configuration, 4 Domain, 5 Text processing, 6 Limits and validation summary |
| `llm` | [`llm.md`](llm.md) | 7 LLM |
| `backend` | [`backend.md`](backend.md) | 8 Services, 9 Storage, 10 HTTP API |
| `ui` | [`ui.md`](ui.md) | 11 Frontend (React), 12 Running the services |
| `testing` | [`testing.md`](testing.md) | 13 Testing |

Containers and CI jobs for them: [`dockerization`](../dockerization/SPEC.md).

## 14. Acceptance criteria

1. The full flow works through the UI against the API with the configured provider: vacancy → requirements → resumes →
   evaluation → ranked list → details → CSV.
2. Every quote shown without a flag exists in its source by `quote_exists`.
3. Every stored rating set came from a response that passed 7.2 parsing; unconfirmed quotes are flagged, never
   silently accepted.
4. No LLM-produced text is cut: requirement text, quote and explanation are stored as returned or repaired.
5. The preview shows the exact text sent to the LLM; the UI warns that it is not masked.
6. Over-limit files are shortened only when the user asks for it, and the shortened resume is marked; the API rejects
   over-limit text.
7. Session data survives an API restart; an expired session is deleted; "New screening" removes all its data.
8. All quality gates pass (13.1).
