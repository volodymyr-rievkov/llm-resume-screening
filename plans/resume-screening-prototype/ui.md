# PLAN: Resume screening prototype, block `ui`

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
- Backend gates (always): `uv run pre-commit run --all-files`, `uv run pytest -m unit`, `uv run pytest -m integration`; unit
  coverage 100%, integration ≥95%. Frontend gate (from session 4): `npm run check` and `npm run build` in `frontend/`; coverage 100%.
- Look up the current documentation of a library before using its API (Context7 when connected, else the official
  site). Versions are fixed in SPEC §11.1; no other dependency without stopping first.
- Texts shown to the user are exact: SPEC first, then the mockup `specs/resume-screening-prototype/ui-mockup.html`.
- **Browser check with Playwright MCP, from session 5 on.** The implementer opens the screens of the session before the commit, compares them with
  the mockup and goes through its main states; the report says what was checked. The orchestrator then does its own check of the
  commit and in the browser. Neither replaces a test.
- **Then the user reviews** and ticks **Approved**. The next session does not start before.
- **Browser checks use the fake LLM, never the user's key:** `uv run python data/review/fake_backend.py` (port 8011, own empty database, sample
  files in `data/review/samples`, markers for errors described at its top) and the frontend with `BACKEND_URL=http://127.0.0.1:8011` and
  `npm run dev -- --port 5184`. Stop both afterwards. The script is a local tool in the gitignored `data/`: don't commit it, don't import it in a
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
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

### Session 4: Frontend scaffold, generated types, CI
- Goal: SPEC §11.1, §11.2 (generation, `client.ts`, `errors.ts`, query client), §11.3 (tokens), §11.10 (setup, CI).
- Files to touch: `frontend/**` (new: configuration, `src/index.css`, `src/main.tsx`, `src/app/App.tsx` with a placeholder page, `src/app/query-client.ts`,
  `src/api/*` except `queries.ts`, `src/test/*`, shadcn `button`, `alert-dialog`, `dialog`, `sheet`, `tabs`, `input`, `textarea`, `sonner`), `scripts/export_openapi.py`,
  `.github/workflows/frontend-checks.yaml`, `.gitignore` (`frontend/node_modules/`, `dist/`, `coverage/`, `openapi.json`, Playwright output),
  `.pre-commit-config.yaml` (large-file exclude: `(^|/)(uv\.lock|package-lock\.json)$`), `CLAUDE.md`, `.claude/agents/plan-implementer.md`.
- Steps:
  1. Create the project by hand from SPEC §11.1; run `npx shadcn@latest init` and `add` for the listed components; map their variables to our tokens.
  2. `export_openapi.py`, `npm run api:types`, commit `schema.d.ts`.
  3. `request`, `toApiError`, the client with an `onSessionResponse` callback (session 5 connects it to `markActivity`).
  4. CI job `checks` (the `e2e` job comes in session 13).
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
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

### Session 8: Drag and drop
- Goal: SPEC §11.6 "Drag and drop".
- Files to touch: `src/requirements/RequirementsPage.tsx`, `Column.tsx`, `RequirementCard.tsx`, a hook `useBoardDrag.ts`, tests.
- Tests to write first (red), with the `DndContext` stub: reorder in a column; move to another and to an empty column; the pushed-out toast; drop outside and
  cancel restore the board; the same place sends nothing; a declined question restores the board; the cache changes before the answer; an error restores the server's
  list; two quick moves are sent one after the other; announcements name requirement and column.
- Acceptance (orchestrator, real browser): mouse and keyboard, a full column, an empty column, page scroll during a drag, the card buttons still work.
- Commit: `feature(frontend): move requirements between categories by dragging`
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

### Session 10: Results step
- Goal: SPEC §11.9 without the panel; `ScoreRing`, small `RatingBars`.
- Files to touch: `src/results/**`, `src/components/ScoreRing.tsx`, `RatingBars.tsx`, tests.
- Tests to write first (red): columns, order and server ranks; empty texts when idle and while running; progress; waiting box with pending, with some and with only failed
  resumes; single list without critical requirements; card tags; bars sorted with counts and titles, a category without ratings is left out; ring at 0 and 100; download
  saves the blob under the right name, disabled without results, error toast.
- Commit: `feature(frontend): add the results step with ranked groups and csv download`
- [ ] Done
- [ ] Approved

### Session 11: Candidate panel
- Goal: SPEC §11.9 "Panel", large `RatingBars`, preview from the Resumes step.
- Files to touch: `src/results/CandidatePanel.tsx`, `ResultsPage.tsx`, `src/resumes/ResumesPage.tsx`, `src/components/RatingBars.tsx`, tests.
- Tests to write first (red): opens from both steps on the right tab; no Evaluation tab without a result; ratings, quotes and the unconfirmed flag; a click on a segment moves to its
  requirement; line breaks and the shortened note; the text is requested once for two openings; closes by button and Escape and returns the focus; the panel closes when its
  resume disappears.
- Commit: `feature(frontend): show candidate ratings and resume text in a side panel`
- [ ] Done
- [ ] Approved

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
- [ ] Done
- [ ] Approved

### Session 13: End-to-end tests
- **Blocked:** first discuss the scenarios with the user, then the orchestrator completes SPEC §11.11 and this session (files, scenarios, fake LLM answers).
- Goal: SPEC §11.11; job `e2e` in `frontend-checks.yaml`.
- Commit: `test(frontend): cover the main user paths end to end`
- [ ] Done
- [ ] Approved

### Session 14: Start and stop commands, README, real run
- Goal: SPEC §12.
- Files to touch: `scripts/services.py`, `tests/unit/scripts/services_test.py`, `Makefile`, `README.md`, `.gitignore` if needed, `pyproject.toml` and `uv.lock` (through
  `uv add --dev psutil types-psutil`).
- Tests to write first (red), with processes, HTTP and time patched: start writes the record; already running; not ready in time stops it and prints the log; stop of the recorded
  process and its children; a reused pid and a missing record stop nothing; status; unknown service name; without a name both.
- Acceptance: on this machine every Makefile target works from PowerShell and Git Bash; a foreign program on port 8000 survives `make stop`; README followed literally from a clean
  clone. Then the orchestrator goes through SPEC §14 with the user in the browser with the real LLM (only the user's key, a few resumes) and reports each criterion.
- Commit: `feature(tooling): add commands to start and stop both services`
- [ ] Done
- [ ] Approved
