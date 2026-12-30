# PLAN: Resume screening prototype, block `ui`

> **Completed: every session is done and approved.** This file is history, not a source of truth. The current state is in
> [the spec](../../specs/resume-screening-prototype/SPEC.md); sections, texts and names cited here are those of the time of the work and may have changed since.
> What was suggested or deferred along the way is in the [backlog](../../specs/backlog/SPEC.md).

Read [`PLAN.md`](PLAN.md) first: execution rules, session report format and the index of blocks.

## ui

React frontend as a separate service, the backend changes it needs, end-to-end tests, and the commands to run
everything. Branch `feat/resume-screening-prototype-ui`, sessions in order, one pull request at the end.

Rules for every session of this block:
- The SPEC describes the state **after the last session**. Implement only what the session names, and don't report the rest
  as a contradiction.
- `src/…` in sessions 1–3 is relative to `src/llm_resume_screening/`, `unit/…` to `tests/unit/llm_resume_screening/`; from session 4
  on, `src/…` and `e2e/…` are relative to `frontend/`.
- Tests first and seen red, in both languages. Existing tests that assert a rule the SPEC changed are listed under
  **Replaces**: rewrite them for the new rule, never delete the case silently, and list them in the report.
- Backend gates (always): `uv run pre-commit run --all-files`, `uv run pytest -m unit`, `uv run pytest -m integration`. Frontend gate (from session 4): `npm run check` and `npm run build` in `frontend/`. Coverage of both: at least the
  thresholds of SPEC §13.1.
- Look up the current documentation of a library before using its API (Context7 when connected, else the official
  site). Versions are fixed in SPEC §11.1; no other dependency without stopping first.
- Texts shown to the user are exact: SPEC first, then the mockup `specs/resume-screening-prototype/ui-mockup.html` (deleted later, only in git history).
- **Browser check with Playwright MCP, from session 5 on.** The implementer opens the screens of the session before the commit, compares them with
  the mockup and goes through its main states; the report says what was checked. The orchestrator then does its own check of the
  commit and in the browser. Neither replaces a test.
- **Then the user reviews** and ticks **Approved**. The next session does not start before.
- **Browser checks use the fake LLM, never the user's key:** `uv run python data/review/fake_backend.py` (port 8011, own empty database, sample
  files in `data/review/samples`, markers for errors described at its top) and the frontend with `BACKEND_URL=http://127.0.0.1:8011` and
  `npm run dev -- --port 5184 --bypass-lock` (without the flag Vite refuses to start next to the user's own dev server). Stop both afterwards. The script is a local tool in the gitignored `data/`: don't commit it, don't import it in a
  test. If it is missing or no longer fits the API, the orchestrator repairs it. Session 13 writes its own, committed fake LLM.

Before session 1 (user or orchestrator): delete `data/app.db` (old schema, approved by the user).
Before session 4 (user): Node 24 installed; the Playwright MCP server enabled for the project.

### Session 1: Config endpoint, vacancy name, shortened flag
- Goal: SPEC §10 (`ConfigOut`, vacancy routes, `ResumeIn`/`ResumeOut`), §8.10, §8.3, §8.6, §8.7, §9.1, §4.1, §2.1.
- Files to touch: `pyproject.toml` and `uv.lock` (only through `uv`), `src/api/routes/config.py` (new), `src/api/routes/vacancy.py`,
  `resumes.py`, `files.py`, `sessions.py`, `src/api/schemas.py`, `src/api/app.py`, `src/domain/rules.py`,
  `src/services/resumes_service.py`, `results_service.py`, `csv_export.py`, `text_checks.py`, `src/domain/models.py`, `src/storage/database.py`,
  `src/storage/repository.py`, `tests/shared/factories/domain.py`, the matching unit tests, `tests/integration/repository_sqlite_test.py`,
  `tests/integration/api_services_test.py`.
- Steps:
  1. `uv remove streamlit`; `uv remove httpx` and `uv add --dev httpx` (only tests import it).
  2. Schema, `Session.vacancy_name`, `Resume.shortened`, repository `set_vacancy(session_id, name, text)` and `set_vacancy_name`.
  3. `MAX_VACANCY_NAME_CHARS`; `PUT`, `PATCH` and `GET` vacancy.
  4. `shortened` through `add_resume`, `ResumeOut`, `CandidateResult`, `PendingCandidate` and the CSV.
  5. `GET /config`. Remove what it replaces: `FileTextOut.max_chars`, `SessionOut.max_resumes`, `RequirementsOut.limits`.
  6. The `text_too_short` message without "(scanned file?)".
- Tests to write first (red):
  - unit, config route: every field equals the settings and rules, with non-default settings; extensions sorted.
  - unit, vacancy routes: PUT stores and returns the name; same text with a new name → `changed=false`, name stored, requirements kept,
    evaluation not cancelled; PATCH; a name is stripped; a blank name is stored as empty by both routes; PATCH without a vacancy → 409 `no_vacancy`; a name of 101 characters → 422;
    a lone surrogate in the name.
  - unit, resumes, results, CSV: `shortened` true and false in each output, also for a resume that is not evaluated; default false.
  - integration, repository ↔ SQLite: name and flag survive a reload; `set_vacancy_name` keeps requirements and ratings.
- Replaces: assertions on the three removed fields, the CSV header, the old message, `set_vacancy` calls.
- Commit: `feature(api): serve the limits and store vacancy name and shortened resumes`
- [x] Done
- [x] Approved

### Session 2: Requirement order decides what is included
- Goal: SPEC §8.2, §9.2 (included refresh, new methods), §10 (requirements routes, `rated`).
- Files to touch: `src/services/requirements_service.py`, `errors.py`, `src/storage/repository.py`, `src/api/routes/requirements.py`,
  `src/api/schemas.py`, `src/api/errors.py`, the matching unit tests, `unit/api/routes/session_locking_test.py`,
  `tests/integration/repository_sqlite_test.py`, `evaluation_runner_repository_test.py`, `api_services_test.py`.
- Steps:
  1. Repository: `_refresh_included`, `reorder_requirements`, `update_requirement_text`, `list_unrated_requirement_ids`; drop
     `NewRequirement.included` and `update_requirement`.
  2. Service: the five functions of §8.2; remove `_ensure_room` and `category_full`; add `requirements_changed`, `last_requirement`.
  3. Routes: `PUT /order`; every requirements route answers with `RequirementsOut` including `rated`.
- Tests to write first (red):
  - integration, repository ↔ SQLite: at the limit and one past it, per category; deleting an included requirement promotes the next; moving
    into a full category pushes the last one out; moving out promotes; order and positions after a reload; other sessions untouched;
    a DONE resume becomes PENDING when an unrated requirement is promoted and stays DONE when a rated one is; a PENDING resume becomes DONE when the
    only unrated requirement drops below the limit; `list_unrated_requirement_ids` with no DONE resume, all rated, one missing.
  - unit, service: order with a missing, unknown and repeated id → `requirements_changed`, nothing cancelled; the same order → nothing
    cancelled or written; a new order cancels before the write; text change sets MANUAL and keeps the quote; the same text (also over-long)
    changes nothing; add to a full category is stored; delete of the only one → `last_requirement`; unknown id → 404 for update and delete.
  - unit, routes: each route returns the full list; `rated` true and false; `PUT /order` holds the session lock.
- Replaces: tests of `category_full`, `included` and `category` in PATCH, 204 on delete, "source never changes".
- Commit: `feature(requirements): derive inclusion from the order and mark edited items as manual`
- [x] Done
- [x] Approved

### Session 3: Running extraction and full re-evaluation
- Goal: SPEC §8.9, §8.5 (evaluation start with `restart`), §9.2 `clear_ratings`, §10 (`SessionOut`, `EvaluationStart`).
- Also SPEC §9.3 (deleting a session at any moment).
- Files to touch: `src/services/extraction_registry.py` (new), `errors.py`, `src/storage/repository.py`, `src/api/app.py`, `dependencies.py`,
  `errors.py`, `schemas.py`, `src/api/routes/requirements.py`, `sessions.py`, `evaluation.py`, the matching unit tests,
  `tests/integration/repository_sqlite_test.py`, `api_services_test.py`, `evaluation_runner_repository_test.py`.
- Tests to write first (red):
  - unit, registry: running only until the task ends; released on an error; a second `run` → `extraction_running` and its work never starts; two
    sessions are independent; `cancel` waits for the end and the caller gets `session_not_found`; `cancel` with nothing running; a cancelled caller
    (shutdown) propagates `CancelledError`.
  - unit, routes: while the fake client waits, `GET session` answers `extracting=true` and a second extract gets 409 without a second LLM
    request; after success and after a failure it is false; `requirement_count`.
  - unit, evaluation route: `restart=true` cancels, clears and starts, in this order; false and no body keep the ratings; without
    requirements → 409 and nothing is cleared.
  - unit, session route: DELETE while the fake client never answers returns 204, the extract request gets 404, nothing of the session is left, and another
    session's extraction goes on; DELETE during an evaluation still works.
  - integration, runner ↔ repository: a restart during a running evaluation rates every requirement of every resume again and leaves no old rating.
- Commit: `feature(api): report a running extraction and re-evaluate all resumes on request`
- [x] Done
- [x] Approved

### Session 4: Frontend scaffold, generated types, CI
- Goal: SPEC §11.1, §11.2 (generation, `client.ts`, `errors.ts`, query client), §11.3 (tokens), §11.10 (setup, CI).
- Files to touch: `frontend/**` (new: configuration, `src/index.css`, `src/main.tsx`, `src/app/App.tsx` with a placeholder page, `src/app/query-client.ts`,
  `src/api/*` except `queries.ts`, `src/test/*`, shadcn `button`, `alert-dialog`, `dialog`, `sheet`, `tabs`, `input`, `textarea`, `sonner`), `scripts/export_openapi.py`,
  `.github/workflows/frontend-lint.yaml`, `frontend-unit-tests.yaml`, `.gitignore` (`frontend/node_modules/`, `dist/`, `coverage/`, `openapi.json`, Playwright output),
  `.pre-commit-config.yaml` (large-file exclude: `(^|/)(uv\.lock|package-lock\.json)$`), `CLAUDE.md`, `.claude/agents/plan-implementer.md`.
- Steps:
  1. Create the project by hand from SPEC §11.1; run `npx shadcn@latest init` and `add` for the listed components; map their variables to our tokens.
  2. `export_openapi.py`, `npm run api:types`, commit `schema.d.ts`.
  3. `request`, `toApiError`, the client with an `onSessionResponse` callback (session 5 connects it to `markActivity`).
  4. The frontend workflows (the end-to-end one comes in session 13, the names and the coverage check of SPEC §13.1 in session 15).
  5. `CLAUDE.md`: section "Frontend (`frontend/`)": npm only; TDD applies; tests next to the files, builders from `src/test/factories.ts`, MSW instead of mocking hooks;
     never edit generated files, run `npm run api:types` after an API change; no limit from the backend written in the frontend; gate `npm run check` and `npm run build`.
     The implementer agent's final step names the same gate for frontend changes.
- Tests to write first (red): `toApiError` for every row of the table; `request` returns data, throws for an error answer and for a rejected
  `fetch`; the session callback fires for 200 and 409 of a session path, not for 404 nor `/api/config`; the upload serializer produces `FormData` with the file; the
  placeholder page renders.
- Watch out: if jsdom's `FormData` or `File` cannot be read by MSW, assert the request's URL and method in component tests and
  check the serializer directly; report it.
- Acceptance: `npm run check` and `npm run build` pass; `npm run dev` shows the page and `/api/config` answers through the proxy; a changed
  response model makes the type check of CI fail (try it locally, don't commit).
- Commit: `feature(frontend): add the react project with generated api types and ci checks`
- [x] Done
- [x] Approved

### Session 5: Session, header, time left, start over
- Goal: SPEC §11.4, §11.2 (`queries.ts`), §11.3 (`ConfirmProvider`, `lib/format.ts`), §11.9 "Download" (`results-file.ts`, needed by the dialogs).
- Files to touch: `src/app/App.tsx`, `src/main.tsx`, `src/api/queries.ts`, `src/session/**`, `src/components/ConfirmProvider.tsx`, `Notice.tsx`, `Tag.tsx`,
  `src/lib/format.ts`, `src/results/results-file.ts`, empty step pages, tests.
- Tests to write first (red):
  - home: no stored id creates a session; a stored one is reused; a dead one is replaced; with requirements it opens step 2; a network error offers "Try
    again"; one session only under `StrictMode`.
  - stepper: reachable steps for each combination of counts and `extracting`; a URL of an unreachable step and an unknown URL redirect.
  - time left: texts at 24 h, 59 min, 59 s; it restarts after a session request and not after a 404; the last hour shows "Keep it" and, only with an evaluated
    candidate, "Download CSV"; zero opens the expired dialog; `session_not_found` opens it too; its button leads to a new session.
  - start over: cancel changes nothing; confirm deletes, creates and navigates; a 404 on delete is fine; available while extracting and
    evaluating, with the extra sentence; a late `session_not_found` of the old session shows nothing.
  - file name: spaces, punctuation, Cyrillic, empty name, local time with leading zeros.
- Commit: `feature(frontend): add the session shell with steps, time left and start over`
- [x] Done
- [x] Approved

### Session 6: Vacancy step
- Goal: SPEC §11.5, `lib/text.ts`, vacancy part of `DraftsProvider`.
- Files to touch: `src/vacancy/**`, `src/session/drafts.tsx`, `vacancy-draft-storage.ts`, `src/lib/text.ts`, a shared `src/lib/read-file.ts` (client checks and `POST /files/text`, used again in
  session 9), `src/test/factories.ts`, tests.
- Tests to write first (red):
  - text helpers: emoji count as one character, `shorten` does not split them, whitespace is not meaningful.
  - each hint and its boundary (49/50 meaningful characters, 10,000/10,001); "Cut the end"; limits come from a non-default config.
  - file: loaded with tag and name; button and drop; every error text; replace confirmation accepted and declined, not asked for a blank field; "Remove file" keeps the text;
    "Edited" for a changed file text and for a changed stored text.
  - extraction: first one without a question; again with the question and its evaluating sentence; the requests in order with `replace: true`; success navigates; failure
    shows the message and "Try again" repeats without a question; the draft survives a change of step.
  - draft storage: restored after a reload with name, text, file tag and "Edited"; written after the pause (fake timers) and on `pagehide`; removed after
    an extraction, "Start over" and expiry; another session's draft is not read; a full or broken storage does not break the page.
  - reload while extracting: running state, then Requirements; with no requirements the failure notice.
  - name saved on blur only when changed and only with a stored vacancy.
- Commit: `feature(frontend): add the vacancy step with file loading and extraction`
- [x] Done
- [x] Approved

### Session 7: Requirements step without dragging
- Goal: SPEC §11.6 except "Drag and drop".
- Files to touch: `src/requirements/**`, `src/api/queries.ts`, `src/test/factories.ts`, tests.
- Tests to write first (red):
  - `board.ts`: every function, incl. empty columns, move within a column up and down, to the start and end of another, limits reached exactly, promotion on
    delete, `pushedOut` undefined for a deleted card.
  - cards: tags, details for LLM, edited and manual requirements, one open at a time, dimmed below the line; explanation uses the weights from config.
  - add, edit, delete: request, new list shown, toasts (above and below the line); unchanged or empty text sends nothing; the only requirement cannot be deleted.
  - `useRequirementChange`: all three paths; declining sends nothing; no question without evaluated candidates or when all newly included are rated; an error
    shows the message and refetches.
  - notices: edited vacancy, nothing critical.
- Commit: `feature(frontend): add the requirements step with editing and change warnings`
- [x] Done
- [x] Approved

### Session 8: Drag and drop
- Goal: SPEC §11.6 "Drag and drop".
- Files to touch: `src/requirements/RequirementsPage.tsx`, `Column.tsx`, `RequirementCard.tsx`, a hook `useBoardDrag.ts`, tests.
- Tests to write first (red), with the `DndContext` stub: reorder in a column; move to another and to an empty column; the pushed-out toast; drop outside and
  cancel restore the board; the same place sends nothing; a declined question restores the board; the cache changes before the answer; an error restores the server's
  list; two quick moves are sent one after the other; announcements name requirement and column.
- Acceptance (orchestrator, real browser): mouse and keyboard, a full column, an empty column, page scroll during a drag, the card buttons still work.
- Commit: `feature(frontend): move requirements between categories by dragging`
- [x] Done
- [x] Approved

### Session 8a: Fixes after the review of sessions 4-8
- Goal: SPEC §11.3, §11.4 as changed after the review: the name, the "New screening" button, Enter in the dialogs (`ConfirmProvider`,
  "Enter in a question"; §11.6 "Edit / + Add requirement"). The order of the file formats is already right in the code.
- Files to touch: `index.html`, `src/session/Header.tsx`, `src/session/useStartOver.ts`, `src/components/ConfirmProvider.tsx`,
  `src/requirements/RequirementDialog.tsx`, `src/requirements/useRequirementChange.ts`, their tests, other tests that name the old texts.
- **Replaces:** tests that look for "Resume screening", "Start over", "Start over?" or "Delete and start over": the same cases with the new
  texts. File and function names (`useStartOver`) stay.
- Steps:
  1. Texts in the header, the page title and the start-over question; the button `variant="outline"`, transparent on the gradient with a
     light border and the lucide `Plus` icon (`aria-hidden`), readable in rest, hover and focus.
  2. `confirmOnEnter` through the popup's `initialFocus`, with the native Enter of the focused button; no global key listener.
     `ConfirmProvider` and `RequirementDialog` ignore a held Enter. The expired dialog stays as it is.
  3. Enter in `RequirementDialog` runs the existing `submit`.
- Tests to write first (red):
  - `ConfirmProvider`: Enter confirms by default, also for a destructive question and with "Download CSV" shown; with `confirmOnEnter: false`
    Enter cancels, also with "Download CSV" shown; Escape cancels in both; a held Enter answers nothing.
  - `RequirementDialog`: Enter adds and saves; Shift+Enter keeps the dialog open and adds a line; Enter with an empty or an unchanged text closes without a
    request; a held Enter and one during a composition do not submit.
  - pages: Enter deletes a requirement; Enter applies a change that needs a new evaluation; Enter keeps a running evaluation and the change is not
    applied; Enter in "Start a new screening?" deletes nothing; Enter confirms the re-extraction and the replacement of the text.
  - header: the new name and button; the button opens the question.
- Acceptance (implementer, then orchestrator, real browser): every dialog above by keyboard only, Enter held down on "Add" when the evaluation question
  follows; the header at 1280 and 390 px without horizontal overflow.
- Commit: `feature(frontend): confirm dialogs with enter and make the header clearer`
- [x] Done
- [x] Approved

### Session 9: Resumes step
- Goal: SPEC §11.7, the watcher and actions of §11.8.
- Files to touch: `src/resumes/**`, `src/results/useEvaluation.ts`, `src/session/SessionLayout.tsx`, `src/session/drafts.tsx`, tests.
- Tests to write first (red):
  - queue: files are sent in order, one at a time; a second batch joins; each outcome row; one summary toast; one failing file does not stop the rest.
  - too long: not sent without consent; "Shorten" sends the cut text with `shortened: true`; "Shorten all"; "Do not add"; the skip hint.
  - remove: asks only for an evaluated resume; disabled while processing; the 409 message.
  - buttons for each state; `restart` asks, `start` does not; both navigate.
  - watcher (fake timers): polls only while running; refreshes on progress; the two final toasts; none after a stop.
- Commit: `feature(frontend): add the resumes step with upload states and evaluation start`
- [x] Done
- [x] Approved

### Session 10: Results step
- Goal: SPEC §11.9 without the panel; `ScoreRing`, small `RatingBars`.
- Files to touch: `src/results/**`, `src/components/ScoreRing.tsx`, `RatingBars.tsx`, tests.
- Tests to write first (red): columns, order and server ranks; empty texts when idle and while running; progress; waiting box with pending, with some and with only failed
  resumes; single list without critical requirements; card tags; bars sorted with counts and titles, a category without ratings is left out; ring at 0 and 100; download
  saves the blob under the right name, disabled without results, error toast.
- Commit: `feature(frontend): add the results step with ranked groups and csv download`
- [x] Done
- [x] Approved

### Session 11: Candidate panel
- Goal: SPEC §11.9 "Panel", large `RatingBars`, preview from the Resumes step.
- Files to touch: `src/results/CandidatePanel.tsx`, `ResultsPage.tsx`, `src/resumes/ResumesPage.tsx`, `src/components/RatingBars.tsx`, tests.
- Tests to write first (red): opens from both steps on the right tab; no Evaluation tab without a result; ratings, quotes and the unconfirmed flag; a click on a segment moves to its
  requirement; line breaks and the shortened note; the text is requested once for two openings; closes by button and Escape and returns the focus; the panel closes when its
  resume disappears.
- Commit: `feature(frontend): show candidate ratings and resume text in a side panel`
- [x] Done
- [x] Approved

### Session 12: From a quote to its place in the resume
- Goal: SPEC §5.3 `find_quote`, §10 (`…/resumes/{rid}/quotes`), §11.9 "From a quote to the resume".
- Files to touch: `src/llm_resume_screening/text/quotes.py`, `api/routes/resumes.py`, `api/schemas.py`, the matching unit tests,
  `tests/integration/cleaning_quotes_test.py`, `frontend/src/api/schema.d.ts` (generated), `src/api/queries.ts`, `src/results/CandidatePanel.tsx`, tests.
- Tests to write first (red):
  - unit, `find_quote`: the source slice at the offsets for other quote marks and dashes, a line break or several spaces inside the quote, characters special in a regex,
    an emoji before the quote; first of two matches; empty and missing quote → None.
  - integration, cleaning ↔ quotes: for noisy raw texts after `clean_text`, `find_quote` finds a place exactly when `quote_exists` is True.
  - unit, route: only confirmed quotes; rating 0 left out; only this resume; not evaluated → empty list; unknown resume → 404.
  - panel: a click shows the right text marked, also after an emoji; a second quote replaces the mark; an unconfirmed quote is not a button; the scroll position on
    return; keyboard use.
- Commit: `feature(results): open the place of a quote in the resume text`
- [x] Done
- [x] Approved

### Session 12a: Fixes after the review of sessions 9-12
- Goal: SPEC §5.2 step 3 (second NFKC), §11.3 (place of the toasts), §11.4 "Every step opens at its top", §11.7 "1 character over",
  §11.9 (error of the results in the panel).
- Files to touch: `src/llm_resume_screening/text/cleaning.py`, `src/app/App.tsx`, `src/session/SessionLayout.tsx`,
  `src/resumes/FileRow.tsx`, `src/results/CandidatePanel.tsx`, `src/test/setup.ts`, the matching tests.
- **Replaces:** the assertion "1 characters over" in `useUpload.test.tsx`: the same case with "1 character over".
- Tests to write first (red):
  - `clean_text`: a letter and its accent around a zero-width character, a soft hyphen or a control character are joined; still idempotent.
    Integration, cleaning ↔ quotes: such a word is found by `find_quote`.
  - a toast is at the bottom left.
  - a change of step scrolls to the top; a new render of the same step does not.
  - panel from the Resumes step: failed results show the error and the text; "Try again" brings the Evaluation tab and stays on the text.
- Commit: `fix(frontend): open steps at the top and clear up messages and errors`, `fix(text): join letters with their accents after cleaning`
- [x] Done
- [x] Approved

### Session 12b: Quotes in the vacancy, long quotes, evaluation buttons
- Goal: SPEC §8.1 step 4, §8.4 step 4, §10 (`quote_place`), §11.3 (`SidePanel`, `QuoteText`, `MarkedText`, `useQuoteMark`), §11.6 (quote to
  the vacancy, "Show vacancy", vacancy panel), §11.7 "Buttons", §11.9 ("Re-evaluate all"). No change of prompts, schemas of the LLM or the database.
- Paths: `src/llm_resume_screening/…` and `tests/…` from the root of the repository, the rest relative to `frontend/`. Three parts, in order, one commit at the end.

**Part 1: a long quote that is in the text is confirmed**
- Files: `src/llm_resume_screening/services/requirements_extractor.py`, `services/resume_evaluator.py`; `requirements_extractor_test.py`,
  `resume_evaluator_test.py` (unit), `requirements_extractor_llm_test.py`, `resume_evaluator_llm_test.py` (integration).
- Steps: `_finalize(candidates, vacancy_text)` sets `quote_confirmed=quote_exists(c.quote, vacancy_text)`. `_final_draft` passes
  `confirmed=quote_exists(item.quote or "", ctx.resume_text)`; the constant `QUOTE_PROBLEMS` goes away. `_classify` and the retries stay as they are.
- Tests to write first (red):
  - unit, extractor: a 200-character quote never repaired → all attempts used, the quote kept uncut, confirmed when it is in the vacancy;
    the same quote not in the vacancy → not confirmed (green before too: a guard).
  - unit, evaluator: a quote one character over the limit in every response and in the resume → all attempts used, confirmed.
    The existing `quote_too_long` case (not in the resume) stays unconfirmed.
  - integration, both loops: a Cyrillic quote of 158 characters from the text → asked again with "quote is longer than 150 characters", then confirmed.

**Part 2: from a quote to its place in the vacancy**
- Files: `src/llm_resume_screening/api/schemas.py`, `api/routes/requirements.py`; `schemas_test.py`, `routes/requirements_test.py` (unit),
  `tests/integration/api_services_test.py`; `src/api/schema.d.ts` (generated), `src/api/types.ts`, `src/components/SidePanel.tsx`, `QuoteText.tsx`,
  `MarkedText.tsx` (new), `src/components/useQuoteMark.ts` (moved from `src/results/`), `src/results/CandidatePanel.tsx`, `EvaluationTab.tsx`,
  `ResumeTextTab.tsx`, `src/requirements/VacancyPanel.tsx` (new), `RequirementCard.tsx`, `RequirementsPage.tsx`, `src/test/factories.ts`,
  `src/requirements/VacancyPanel.test.tsx` (new), `RequirementCard.test.tsx`, `RequirementsPage.test.tsx`.
- Steps:
  1. Backend: `QuotePlaceOut(BaseModel)` with `start`, `end`; `QuoteLocationOut(QuotePlaceOut)` adds `requirement_id`. `RequirementOut.quote_place` and the
     signatures of §10. `_current(repo, session: Session, settings)` instead of the session id; after a change it gets `fresh`.
  2. `npm run api:types`; `QuotePlace = Schemas["QuotePlaceOut"]` in `types.ts`; `buildRequirement` gets `quote_place: null`.
  3. Refactor with the panel tests green and unchanged: take `SidePanel` out of `CandidatePanel` (sheet classes, header, exported body classes),
     `QuoteText` out of `EvaluationTab` (it keeps its `blockquote` and passes `bg-bg`), `MarkedText` out of `ResumeTextTab` (which keeps the
     wrapper with `data-testid="resume-text"`); move `useQuoteMark`, whose types become `QuotePlace`; `show(place?)`.
  4. `CardActions.onShowQuote: (place: QuotePlace) => void`. The card passes `bg-surface` to `QuoteText`, because the card itself is `bg-bg`.
  5. `RequirementsPage` holds `useQuoteMark()` and whether the panel is open. A quote: `show(place)`, open. "Show vacancy": `show()`, open.
     The text may be in the cache, so the mark can mount together with the panel: with a mark `initialFocus={false}` (the mark takes the
     focus), without one the default (the Close button).
- **Replaces:** `_out` in `routes/requirements_test.py` and the exact dump in `schemas_test.py` get `quote_place: None`; the `from_domain` calls in
  `schemas_test.py` get the vacancy text.
- Tests to write first (red):
  - unit, `RequirementOut`: the place of a confirmed quote after an emoji and across a line break ("😀 Need:\nPython\nexperience" → 8, 25); None for an
    unconfirmed quote, for a manual requirement, and for a confirmed quote that is not in the text. `RequirementsOut` passes the text to every item.
  - unit, route: GET with the quote in the vacancy, not in it, and a session without a vacancy text.
  - integration, API ↔ services: after an extraction the slice of the stored vacancy at the offsets is the quote; after an edit of the text the
    requirement is manual with the same place.
  - page: the quote is a button only with a place; a click opens the panel with that place marked, focused and scrolled to once, also after an emoji and with
    the vacancy already in the cache; another quote after closing moves the mark; "Show vacancy" after a quote has no mark and does not scroll;
    the whole text with its line breaks and as text (no HTML); the name as title, "Vacancy" without one; the stored text while a draft differs; a failed load with "Try again";
    Escape and Close return the focus to the opener and leave the card open; the keyboard opens the quote and starts no drag.
- Browser check: the panel at desktop and phone width, a quote near the end of a long vacancy, the quote on the card (contrast, hover), and the resume panel as before.

**Part 3: evaluate the new resumes or everyone**
- Files: `src/resumes/EvaluationButtons.tsx`, `src/results/ResultsPage.tsx`, `ResumesPage.test.tsx`, `ResultsPage.test.tsx`.
- Steps: the table of §11.7; in `ResultsPage` the button shows when `!status.running && results.evaluated.length > 0`. The API stays: `restart: true` already
  takes every resume.
- **Replaces:**
  - `ResumesPage.test.tsx` "starts evaluation when %s": both cases hold an evaluated resume, so "Re-evaluate all" and "To results" are now there. Add the same case
    without an evaluated resume (pending and failed only), where neither is.
  - `ResultsPage.test.tsx` "offers to evaluate %s waiting resumes": "Re-evaluate all" is now there. Add the case without an evaluated candidate, where it is not.
- Tests to write first (red):
  - resumes: some done → the three buttons in the order of the table; "To results" goes there without a request; "Re-evaluate all" asks and sends `restart: true`;
    "Evaluate 1 resume" sends `restart: false` without a question. All done and running stay as they are.
  - results: with evaluated and waiting resumes "Re-evaluate all" asks and sends `restart: true`; not while running.
- Browser check: the three buttons at phone width wrap without overlapping.

- Commit: `feature(requirements): open the place of a quote in the vacancy text`
- [x] Done
- [x] Approved

### Session 12c: Shared env file, truthful states
- Goal: the frontend's addresses come from `.env`; the UI no longer reports a success, an end or a time that is not true. SPEC §3.2, §3.3, §8.9, §10 (`extraction_failed`),
  §11.1 (`dev-server.ts`), §11.2 (activity, `networkMode`), §11.3 (`attempt`), §11.4 (`stored-session.ts`), §11.5 "Reload during an extraction", §11.6 (`run` and `remove`
  read the cache; **not** the `ChangeResult` types, which are 12d), §11.8 (toast at the end), §11.9 "Running", §11.10.
- Paths: `src/llm_resume_screening/…`, `tests/…` and `.env.example` from the root of the repository, the rest relative to `frontend/`. Two parts, one commit each.
- Before the session (orchestrator, agreed with the user): in the user's own `.env` remove `API_BASE_URL`, `API_TIMEOUT_SECONDS` and `UI_POLL_SECONDS` (left from the
  dropped Streamlit UI, nothing reads them) and add the two section lines and the frontend section. Change no other line and print no value.

**Part 1: one `.env` with two sections**
- Files: `.env.example`, `tests/integration/settings_env_example_test.py`; `dev-server.ts` (new), `dev-server.test.ts` (new), `vite.config.ts`, `tsconfig.node.json`
  (`include` gets both new files).
- Steps:
  1. `.env.example`: the first line (what to copy and the test data warning) stays, then `# === Backend ===` and the present variables, then `# === Frontend ===` with
     `BACKEND_URL` and `FRONTEND_PORT`.
  2. `dev-server.ts` exports `devServer(env)`; `vite.config.ts` becomes `defineConfig(({ mode }) => ({…}))`, takes `loadEnv` from `vite` and the root of the repository from
     `new URL("..", import.meta.url)`. No `process.env` is left in it. The Vitest `include` and the coverage `include` as in SPEC §11.10.
- **Replaces:** `test_env_example_keys_match_settings_fields` compares only the keys of the backend section; `test_env_example_values_equal_settings_defaults` stays unchanged.
- Tests to write first (red):
  - integration: the file has exactly the two section lines, in this order; the keys before the frontend line equal the fields of `Settings`.
  - `dev-server.test.ts` (`// @vitest-environment node`): nothing set → the defaults; both set; both empty → the defaults; host `127.0.0.1` and `strictPort`; the frontend
    section of the repository's `.env.example` has exactly the two names, and its values give the same options as an empty env.
- Check by hand: with `BACKEND_URL` in `.env` pointing to the fake backend `npm run dev` reaches it; a shell variable wins; after `npm run build` neither name nor address is in `dist/`.
  Use a copy of `.env` for this and put the original back.
- Commit: `feature(config): read the frontend addresses from the shared env file`

**Part 2: states that are true**
- Files: `src/llm_resume_screening/services/extraction_registry.py`, `api/schemas.py`, `api/routes/sessions.py`; `extraction_registry_test.py`, `routes/sessions_test.py` (unit),
  `tests/integration/api_services_test.py`; `src/api/schema.d.ts` (generated), `src/test/factories.ts`, `src/api/client.ts`, `src/app/query-client.ts`, `src/lib/attempt.ts` (new, moved out of
  `src/session/vacancy-draft-storage.ts`), `src/session/stored-session.ts`, `src/vacancy/useExtraction.ts`, `src/requirements/useRequirementChange.ts`, `useRequirementActions.ts`,
  `src/results/useEvaluation.ts`, `ResultsPage.tsx`, `EvaluationBox.tsx`, and the tests next to them.
- Steps:
  1. `ExtractionRegistry`: `_failed: set[str]`. The done callback removes the entry and adds the id when `task.cancelled() or task.exception()`. `run` discards the id when it registers a
     new task; `cancel` discards it at its end, also when nothing was running.
  2. `SessionOut.extraction_failed: bool` from `registry.has_failed(session.id)`; `npm run api:types`; `buildSession` gets `extraction_failed: false`.
  3. `useExtraction`: the failure of an earlier extraction = `session.extraction_failed`, or the watched one ended without requirements. Shown only when nothing runs; the own message first.
     The watched one opens Requirements only when neither is the case.
  4. `client.ts`: call the session listeners only for a status below 500 that is not 404.
  5. `useRequirementChange`: `loadStatus` takes `queryClient.getQueryData(queryKeys.evaluation(sessionId))`, else refetches. `remove` takes the items from the cache after its question, the
     argument only when the cache is empty.
  6. `announceEnd`: `pending + processing > 0` → return, before anything else.
  7. `ResultsPage`: pass the error of the status query on; `Notice tone="bad"` above `ProgressBox`, which gets `stalled` and then has no spinner. The progress bar keeps its last value.
- **Replaces:** the exact options in `query-client.test.ts` (plus `networkMode`, also for mutations); exact dumps of `SessionOut` in `sessions_test.py` and `api_services_test.py` (plus `extraction_failed`).
- Tests to write first (red):
  - unit, registry: false at first; true after an error; true after a cancelled caller; false while the next one runs and after its success; a refused second extraction leaves it; false after
    `cancel`, with a running task and with none; another session is not affected.
  - unit, route: `extraction_failed` false and true.
  - integration, API ↔ services: an extraction succeeds, the next one of the same text fails → the old requirements are still there and `extraction_failed` is true; a third succeeds → false.
  - extraction page: a reload during a re-extraction that fails with the old requirements stored → the notice, still on Vacancy, the draft kept; opened with `extraction_failed` → the notice; "Try
    again" hides it while it runs; the message of the own extraction wins.
  - client: 500 and 502 of a session path do not call the session listeners. `InfoStrip`: in the last hour "Keep it" answered with 500 leaves the time and the warning.
  - query client: after an `offline` event of the browser a query and a mutation are sent (`onlineManager.setOnline(false)`, restored after the test).
  - change: the evaluation ends while "Delete this requirement?" is open → no "Evaluation is running"; the rating question comes when an unrated card moves above the line, and not when that
    card was rated meanwhile.
  - watcher: one failed and some waiting at the end → no toast. Failed only, all done: as before.
  - results: a status request that fails while running → the notice and no spinner, the last count stays; the next answer removes both; not for `session_not_found`; not when nothing runs.
  - storage: with a `localStorage` that throws on access `/` opens a new session, and the direct link of a session shows it.
- Browser check: stop the fake backend during an evaluation and start it again (its database is then new: expect the notice, then the dialog); a failing re-extraction (`vacancy_fails.txt`) with a reload in between.
- Commit: `fix(frontend): show failures, progress and time left as they are`
- [x] Done
- [x] Approved

### Session 12d: Nothing typed or chosen is lost
- Goal: SPEC §11.1 (favicon), §11.3 (`faint`, one question at a time, `nextFocus`), §11.4 ("Expired", `ExpiredDialog`, files beside a drop area, `endsSession`), §11.5 "A file that is read too
  late", §11.6 (dialog, deletion, `ChangeResult`), §11.7 (focus). Frontend only; paths relative to `frontend/`. Needs 12c. One commit.
- Files: `src/components/ConfirmProvider.tsx`, `src/session/useStartOver.ts`, `useExpiry.ts`, `ExpiredDialog.tsx`, `SessionLayout.tsx`, `src/lib/use-file-drop.ts`, `src/lib/next-focus.ts` (new),
  `src/requirements/RequirementDialog.tsx`, `RequirementsPage.tsx`, `Column.tsx`, `useRequirementChange.ts`, `useRequirementSave.ts`, `useRequirementActions.ts`,
  `src/vacancy/useFileLoad.ts`, `src/resumes/DropZone.tsx`, `ResumesPage.tsx`, `useRemoveResume.ts`, `src/index.css`, `public/favicon.svg` (new), `index.html`, and the tests next to them.
- Steps:
  1. **Questions:** the state is a list; the first one is shown, keyed by its id as today. `answer` removes the first; confirmed with `endsSession` → every other one resolves `false` and the list is empty.
  2. **Expiry:** `useExpiry(sessionId, ttlMs, leaving, check)` returns `null | "time" | "gone"`; `check` = the refetch of `useSession`. A tick with no time left calls it when none is in flight and the last
     one is at least `EXPIRY_CHECK_MS = 10_000` ago. Only `onSessionNotFound` sets the value: `"time"` when `ttlMs` is known and `timeLeft(ttlMs) <= 0`, else `"gone"`; once set it stays. `ExpiredDialog` gets it as `reason`.
  3. **Stray files:** `useIgnoreStrayFiles()` in `use-file-drop.ts`, called by `SessionShell`: listeners on `window`; skip events without files and events with `defaultPrevented` (React's handlers of a
     drop area run before).
  4. **Changes:** the types of SPEC §11.6. `useRequirementSave` returns `save` over `mutateAsync` and loses `showError`; the refetch in `onError` stays. `move` does not wait for `save`; `move` and `remove` pass an
     `ApiError` to `showError`. `useBoardDrag` stays as it is.
  5. **Dialog:** `onSubmit: (text: string) => Promise<ChangeResult>`, with `pending` and `error` as state. `"applied"` → `onClose()`; `"declined"` → only `pending` ends; an `ApiError` → its message, none for
     `session_not_found`. While `pending`, `onOpenChange` does nothing: a click in the question on top counts as outside this dialog. The length is `charCount(text.trim())`.
  6. **File load:** each `load` takes the next number of a ref; after reading (also when it failed) and after the question, in this order: extraction started → silent; `isStopped(queue)` of `useUploadStore()` → silent;
     a newer number → silent; unmounted → the toast. "Unmounted" is a ref that an effect sets to false on mount and to true on cleanup (StrictMode).
  7. **Focus:** `nextFocus(document.activeElement)` at the click, before any question; the returned function after the change (`remove`: only when applied; `useRemoveResume`: after the list is refetched and
     only when removed). `data-focus-fallback` on the "+ Add requirement" buttons and the drop zone.
  8. `--color-faint: #776691` (5.1:1 on `surface`, 4.7:1 on `bg`; the old value had 3.6:1 and 3.4:1). `<link rel="icon" type="image/svg+xml" href="/favicon.svg" />`.
- **Replaces:**
  - `ExpiredDialog.test.tsx` "opens when the time is up…": the server now has to answer `session_not_found`; "opens for a query / a change that finds no session" get the text of "The session no longer exists".
  - `useRequirementChange.test.tsx` "shows the message of %s and loads the list again": after an edit or an addition the message is in the dialog; keep the toast case with a deletion. The cases that decline a question after an
    edit or an addition: the dialog is still there with its text.
- Tests to write first (red):
  - questions: a second one waits and comes after the answer, both promises resolve with their own answers, the focus starts anew; `endsSession` confirmed → the waiting ones get `false` and are never shown; declined → the next one is shown.
    On the page: a file read while "Start a new screening?" is open does not change that question.
  - expiry: time up and the session found → no dialog, the full time again; not found → "The session has expired"; no answer → no dialog, no second request within 10 s, then one, and the dialog once it is not found;
    `session_not_found` with time left → "The session no longer exists"; the text stays when the time runs out under the open dialog; nothing while a new screening starts.
  - stray files: a drop of a file beside the drop area is cancelled and adds nothing; on the drop area it is taken once; dragged text is not cancelled; no listener is left after the session page.
  - dialog, for add and edit: open and locked while the request runs; closes once stored; "Keep evaluating" and "Cancel" of the rating question keep it and the text, and a second submit works; an error of the server and no answer
    show the message in it and no toast, the next edit removes it; Escape in the question on top closes only the question; over the limit: count, disabled button, Enter does nothing.
  - file load: left while reading → the toast, no question, the draft as it was; the same when reading fails, and when the step is left with the question open and then confirmed; two files, the first one slower → only the second;
    start over while reading → no toast; under StrictMode a file loads as usual.
  - `nextFocus`: next, previous, only item (fallback), an item without a button is skipped, a disabled button is skipped, the focus elsewhere is left alone, a target that is gone. On the pages: after Delete, Shorten, Shorten all, Do not add, Dismiss and Remove.
- Browser check (jsdom shows none of it): the question on top of the open requirement dialog by mouse and keyboard, with the focus back in the text after "Keep evaluating"; the focus after a deletion; a real file dropped beside the area; two tabs of
  one session, one of them starting over; the icon in the tab; dimmed cards still look dimmed.
- Commit: `fix(frontend): keep typed text, ask one question at a time and check expiry`
- [x] Done
- [x] Approved

### Session 13: End-to-end tests
- Goal: SPEC §11.11. The scenarios were agreed with the user on 2026-12-29: three, and no others. Paths relative to `frontend/` unless they start with `/`.
- Files to touch: `e2e/fake_backend.py`, `e2e/test-data.ts`, `e2e/main-path.spec.ts`, `e2e/drag.spec.ts`, `e2e/reload.spec.ts`, `playwright.config.ts` (all new); `package.json` (script `e2e`: `playwright test`),
  `tsconfig.node.json` (`include` also `playwright.config.ts` and `e2e`), `biome.json` (ignores `playwright-report` and `test-results`); `/pyproject.toml` (per-file ignore `"frontend/e2e/*" = ["INP001"]`), `/.github/workflows/e2e-playwright.yaml` (new). No change in `src/` of
  either side: a defect found by a test is reported first. No new dependency.
- Steps:
  1. **`fake_backend.py`:** `class RuleBasedLlm` with `model = "fake-e2e-model"` and `async def complete_json(self, request: LlmRequest) -> str`; `"ratings"` in `request.schema["properties"]` → evaluation, else extraction. The source is
     the text between `<vacancy>` or `<resume>` tags of `request.user`; the requirements are the JSON list after `Requirements:`. `main()` deletes `data/e2e/app.db*`, then
     `uvicorn.run(create_app(settings, llm, llm), host="127.0.0.1", port=int(argv[0]))` with `Settings(_env_file=None, extraction_llm_api_key="unused", evaluation_llm_api_key="unused", database_path=...)`.
     `data/review/fake_backend.py` shows the pattern; don't import it.
  2. **`playwright.config.ts`:** `testDir: "e2e"`, `fullyParallel: true`, `forbidOnly: !!process.env.CI`, `retries: 0`, `timeout: 30_000`, `expect: { timeout: 10_000 }`, one project `chromium` (`devices["Desktop Chrome"]`),
     `use: { baseURL: "http://127.0.0.1:5183", trace: "retain-on-failure" }`, reporter `list`, in CI also `html` with `open: "never"`. `webServer`, both `reuseExistingServer: false`:
     - `uv run python frontend/e2e/fake_backend.py 8010`, `cwd: ".."`, `url: "http://127.0.0.1:8010/api/config"`;
     - `npx vite build && npx vite preview --port 5183`, `env: { BACKEND_URL: "http://127.0.0.1:8010" }`, `url: "http://127.0.0.1:5183"`. Host, strict port and proxy come from `server` in `vite.config.ts`.
  3. **`test-data.ts`:** the vacancy (`Critical: Python`, `Must have: Docker`, `Must have: Git`, `Nice to have: Kubernetes`, and one plain line), the strong resume (an emoji in the first line, 80 filler lines, then a line per requirement) and the
     weak one (a line with Docker only). No filler or heading may contain a requirement's text. Each text is above the minimum length.
  4. **`main-path.spec.ts`:** `goto("/")`; `vacancy.txt` into "Vacancy file"; "Extract requirements"; each requirement is in the region of its category; "To resumes"; `cv_strong.txt` and `cv_weak.txt` in one choice; "Evaluate 2 resumes".
     Then `cv_strong.txt` is in the region "All critical met" and `cv_weak.txt` in "Not met"; open the strong one: "Score 100.00, rank 1, all critical met"; click the quote of Kubernetes: `mark` inside `resume-text` has exactly that line
     (`toHaveText`) and `toBeInViewport()`. Close the panel; "Download CSV": the name matches `vacancy_results_{date}_{time}.csv`, the content has both file names.
  5. **`drag.spec.ts`:** with the `request` fixture `POST /api/sessions`, `PUT …/vacancy`, `POST …/requirements/extract`; `goto("/s/{id}/requirements")`. Mouse: Docker from Must have to Critical with `dragTo` and its `steps`. Keyboard: focus the
     text of Git, Space, ArrowRight, Space → Nice to have. After each drop wait for the answer of `PUT …/requirements/order` (start waiting before the drop). Between keys wait for the announcement ("Picked up “Git” in Must have.",
     "“Git” is over Nice to have."): dnd-kit ignores a key that comes before it has measured. Reload; check the cards of all three columns.
  6. **`reload.spec.ts`:** `goto("/")`, wait for the step, fill "Vacancy text" with the vacancy and `[slow]`, `reload()` with nothing in between, the text is there. "Extract requirements", wait for "Extracting requirements", `reload()`,
     expect the URL `…/requirements` and the Python card in Critical.
  7. **Workflow:** job `e2e-playwright`, `timeout-minutes: 5` (and `globalTimeout` of 2 minutes in CI), the same guard, Node, uv and install steps as `frontend-api-types`, then `npm run e2e:install` (without `--with-deps`: the runner has the libraries, and the download of fonts from the Ubuntu mirror can hang) and `npm run e2e`; on `failure()` upload
     `frontend/playwright-report/` for 3 days. Browsers are not cached: Playwright's documentation advises against it.
- **Red:** the screens exist, so the tests may pass at once. For each one break the behaviour in a temporary build (a Vite plugin that changes the
  module; the files in `src` stay as they are), see the test fail for that reason and quote the failure in the report:
  - main path: `MarkedText` counts with `text.slice` instead of code points; separately, `scrollIntoView` removed from `useQuoteMark`;
  - drag: no `KeyboardSensor`; separately, no `PointerSensor`;
  - reload: no `pagehide` listener in `drafts.tsx`; separately, `useSession` does not poll while `extracting`.
- Acceptance: `npm run e2e` passes; `npx playwright test --repeat-each=20` passes without one failure; the report gives the measured time of one run, with and without the start of the servers; it also passes while the user's dev server runs
  on 5173; no process is left on 8010 or 5183. Backend and frontend gates as always. The workflow itself can only be checked on GitHub, after the push at the end of the block.
- Out of scope: other browsers, problem files, changes after an evaluation, "Try again", "New screening", the expired session (covered by Vitest and `api_services_test.py`).
- Commit: `test(frontend): cover the main user paths end to end`
- [x] Done
- [x] Approved

### Session 14: Start and stop commands, README
- Goal: SPEC §12. The list of targets was agreed with the user on 2026-12-29. The common check with the real LLM is dropped: the user has already tested the application.
- Files to touch: `scripts/services.py`, `tests/unit/scripts/services_test.py`, `Makefile` (all new), `README.md`, `pyproject.toml` and `uv.lock` (through
  `uv add --dev psutil types-psutil`), `frontend/package.json` (scripts `test:unit`, `e2e:install`), `tests/unit/scripts/conftest.py` (new).
- Tests to write first (red), with processes, HTTP and time patched: start writes the record; already running; port taken; not ready in time and ended early: stopped, the log printed; stop of the recorded
  process and its children, killed when they stay; a reused pid, a process that is gone and a missing record stop nothing; status; unknown service name; without a name both; the addresses from the defaults
  (equal to `.env.example`), from `.env` and from the shell.
- Acceptance: on this machine the Makefile targets work from PowerShell and Git Bash; a foreign program on the port survives `start` and `stop`; no process is left after `stop`.
- Commit: `feature(tooling): add commands to start and stop both services`
- [x] Done
- [x] Approved

### Session 15: CI by part, coverage checks
- Goal: SPEC §13.1, §11.10 (CI). Agreed with the user on 2026-12-29.
- Files to touch, in `.github/workflows/`: `python-tests.yaml` → `backend-tests.yaml`, `frontend-unit-tests.yaml` → `frontend-tests.yaml`, `tests-coverage-check.yaml` → `backend-coverage-check.yaml` (also CRLF → LF), `frontend-coverage-check.yaml` (new).
- Steps:
  1. Rename the workflows, jobs, artifacts and thresholds as in SPEC §13.1.
  2. `backend-coverage-check.yaml`: job `backend` with the steps it had. `frontend-coverage-check.yaml`: job `frontend` reads `coverage-summary.json` with `jq`, without installing anything. A value that is not a number fails.
  3. `frontend-unit-tests` runs the tests with the reporters `text`, `html` and `json-summary` and uploads `frontend/coverage/`; the threshold leaves it.
- Checks (no unit tests: only workflows change): `actionlint` without a finding; the `run` steps of the coverage workflows run locally on real reports: the backend passes; the frontend passes at
  the threshold and fails just below it, with "Unknown" and without the report.
- **On the pull request:** the reports passed between jobs can only be seen there. `master` still requires the old names `unit-tests`, `integration-tests` and `coverage-check / tests-coverage`, which no longer exist, so nothing can be
  merged until the list is changed. After the first green run, and only with the user's approval, replace them with `backend-unit-tests`, `backend-integration-tests`, `backend-coverage / backend` and add `frontend-unit-tests`,
  `frontend-coverage / frontend`, `frontend-lint`, `frontend-api-types`, `e2e-playwright`.
- Commits: `ci(workflows): name checks by part and share one coverage check`; after the review `ci(workflows): give each part its own coverage check`
- [x] Done
- [x] Approved
