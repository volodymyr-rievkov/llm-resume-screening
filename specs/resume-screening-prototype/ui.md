# SPEC: Resume screening prototype, part `ui`

React frontend and the commands that run both services (sections 11–12). Read [`SPEC.md`](SPEC.md) first: it holds the scope and the index of parts; section numbers are global.

**Visual reference:** [`ui-mockup.html`](ui-mockup.html), approved by the user. Open it in a browser. Layout, colours,
spacing, wording and states follow it exactly; where this file and the mockup differ, this file wins. The yellow bar
at the bottom belongs to the mockup only. Its code is not a model for the implementation.

## 11. Frontend (React)

### 11.1 Stack and layout

Node 24 (`frontend/.nvmrc` = `24`; `engines.node` = `>=24`), npm, `package-lock.json` committed.

| Purpose | Package |
|---|---|
| UI | `react`, `react-dom` 19; `react-router` 8, declarative mode, everything imported from `react-router` |
| Build | `vite` 8, `@vitejs/plugin-react` |
| Types | `typescript` **5.9** (`~5.9`): `openapi-typescript` supports only 5.x |
| Styles | `tailwindcss` 4 with `@tailwindcss/vite`; shadcn/ui components; `lucide-react` icons |
| Server state | `@tanstack/react-query` 5 |
| API | `openapi-fetch`; dev: `openapi-typescript` |
| Drag and drop | `@dnd-kit/core` 6, `@dnd-kit/sortable`, `@dnd-kit/utilities` |
| Toasts | `sonner` |
| Lint and format | `@biomejs/biome` |
| Tests | `vitest`, `@vitest/coverage-v8`, `jsdom`, `@testing-library/react`, `@testing-library/user-event`, `@testing-library/jest-dom`, `msw`, `@playwright/test` |

```
frontend/
  index.html  package.json  .nvmrc  biome.json  components.json  vite.config.ts (also the Vitest config)
  tsconfig.json  tsconfig.app.json  tsconfig.node.json  playwright.config.ts  e2e/
  src/
    main.tsx                    entry point: providers and <App/>
    index.css                   Tailwind import and design tokens (11.3)
    app/App.tsx                 routes (11.4)
    app/query-client.ts         createQueryClient()
    api/schema.d.ts             generated, never edited
    api/client.ts               openapi-fetch client, request()
    api/errors.ts               ApiError, toApiError
    api/types.ts                short names for generated types
    api/queries.ts              query keys and useQuery hooks
    session/                    HomePage, SessionLayout, Header, Stepper, InfoStrip, ExpiredDialog,
                                activity.ts, stored-session.ts, drafts.tsx, vacancy-draft-storage.ts, useStartOver.ts
    vacancy/                    VacancyPage, useExtraction.ts
    requirements/               RequirementsPage, Column, RequirementCard, RequirementDialog, board.ts,
                                useRequirementChange.ts
    resumes/                    ResumesPage, DropZone, FileRow, useUpload.ts
    results/                    ResultsPage, GroupColumn, CandidateCard, CandidatePanel, results-file.ts,
                                useEvaluation.ts
    components/                 ConfirmProvider, ScoreRing, RatingBars, Tag, Notice
    components/ui/              shadcn/ui output, not edited except for token classes
    lib/format.ts  lib/text.ts
    test/setup.ts  test/server.ts  test/factories.ts  test/render.tsx
```
Tests sit next to the file they test (`board.ts` → `board.test.ts`). Path alias `@/` → `src/`. No comments in
`tsconfig*.json` (the `check-json` hook reads them). `strict` and `noUncheckedIndexedAccess` are on.

`npm run` scripts: `dev` (`vite`), `build` (`tsc -b && vite build`), `lint` (`biome check .`), `format` (`biome check
--write .`), `typecheck` (`tsc -b --noEmit`), `test` (`vitest run --coverage`), `test:watch` (`vitest`), `check` (lint,
typecheck, test), `api:types` (11.2), `e2e` (`playwright test`).

`vite.config.ts`: `server` = `{host: "127.0.0.1", port: 5173, strictPort: true, proxy: {"/api": process.env.BACKEND_URL
?? "http://127.0.0.1:8000"}}`. `127.0.0.1` and not `localhost`: on Windows `localhost` tries IPv6 first and adds about
2 s to a new connection.

### 11.2 API access

- **Generated types.** `scripts/export_openapi.py <output path>` builds `create_app(Settings(_env_file=None,
  extraction_llm_api_key="unused", evaluation_llm_api_key="unused"))` and writes `app.openapi()` as JSON (indent 2,
  UTF-8). It starts nothing and reads no `.env`. `npm run api:types` = `uv run ../scripts/export_openapi.py openapi.json
  && openapi-typescript openapi.json -o src/api/schema.d.ts`; `frontend/openapi.json` is gitignored. CI regenerates the
  file and fails when it differs from the committed one.
- `api/client.ts`: `createClient<paths>({baseUrl: window.location.origin})` (an absolute base: `fetch` in the tests
  rejects relative URLs). A middleware calls `markActivity()` (11.4) for every response to a path with
  `/sessions/{session_id}` whose status is not 404.
- `async function request<T>(call: Promise<{data?: T; error?: unknown; response: Response}>): Promise<T>` returns `data`
  or throws an `ApiError`. All hooks use it. The query's `signal` is not passed on (jsdom's `AbortSignal` is not
  accepted by Node's `fetch`).
- `class ApiError extends Error { code: string; status: number | null }`. `toApiError(status, body)`:

  | Case | `code` | `message` |
  |---|---|---|
  | `body.detail` is `{code, message}` | that code | that message |
  | any other answer (FastAPI 422, proxy 5xx, not JSON) | `unexpected` | "The server gave an unexpected answer. Check that the backend is running." |
  | `fetch` rejected | `network`, status null | "Cannot reach the server. Check that the backend is running." |

- File upload: `body: {file}` with a `bodySerializer` that returns a `FormData`; no `Content-Type` header is set.
- **Query client** (`createQueryClient()`): `retry: false`, `refetchOnWindowFocus: false`, `staleTime: 0`.
- **Query keys and hooks** (`api/queries.ts`), `id` = session id:

  | Hook | Key | Notes |
  |---|---|---|
  | `useConfig()` | `["config"]` | `staleTime: Infinity` |
  | `useSession(id)` | `["session", id]` | polls every 1000 ms while `extracting` |
  | `useVacancy(id, enabled)` | `["session", id, "vacancy"]` | enabled when `has_vacancy` |
  | `useRequirements(id)` | `["session", id, "requirements"]` | |
  | `useResumes(id)` | `["session", id, "resumes"]` | |
  | `useResumeText(id, resumeId)` | `["session", id, "resume-text", resumeId]` | `staleTime: Infinity`: the text never changes, so a second preview is instant |
  | `useQuoteLocations(id, resumeId, enabled)` | `["session", id, "quotes", resumeId]` | loaded when the panel opens for an evaluated resume |
  | `useEvaluationStatus(id)` | `["session", id, "evaluation"]` | polls every 1000 ms while `running` (constant `POLL_INTERVAL_MS`) |
  | `useResults(id)` | `["session", id, "results"]` | |

  The server is the only source of truth: no copy of its data in component state. After a mutation the affected
  queries are invalidated; `["session", id]` is a prefix of all of them and invalidates everything of the session.

### 11.3 Design tokens and shared components

`src/index.css` defines these tokens in `@theme` (plus the shadcn variables mapped to them); components use the
token classes, never raw colours. Light theme only. Font: `"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif`.

| Token | Value | Use |
|---|---|---|
| `bg` / `surface` | `#f8f4fd` / `#ffffff` | page, cards in columns / panels, columns |
| `ink` / `muted` / `faint` | `#24123f` / `#655380` / `#8f7fa8` | text / secondary / dimmed (cards below the line, rank) |
| `line` / `line-strong` | `#e8def5` / `#cdbbe6` | borders |
| `accent` / `accent-dark` / `accent-soft` | `#6a2bd9` / `#5320b0` / `#efe5ff` | focus, links / text on soft / highlights |
| `grad` | `linear-gradient(100deg, #5b2bd9, #c4307a)` | header, primary buttons, progress bar only |
| `ring-from` / `ring-to` | `#5b2bd9` / `#d6438a` | score ring |
| `cat-critical` / `cat-must` / `cat-nice` | `#5b2bd9` / `#a03fc0` / `#e38dbd` | top edge of the requirement columns |
| `good` / `good-soft` | `#1c7c46` / `#e7f4ec` | rating Met, group 1 |
| `warn` / `warn-mark` / `warn-soft` | `#8f5a00` / `#c98a12` / `#fdf3dd` | text / marks of rating Partly met, group 2 |
| `bad` / `bad-soft` | `#b3372b` / `#fbebe9` | rating Not found, group 3, errors |

Green, amber and red mean ratings, groups and states only, never decoration. Every coloured state also has a text.
Animations (card landing, ring) are off under `prefers-reduced-motion`.

- `ConfirmProvider` / `useConfirm(): (options) => Promise<boolean>`, one dialog for the app. Options: `{title, body,
  confirmLabel, cancelLabel = "Cancel", destructive = false, offerCsv = false}`. `offerCsv` adds "Download CSV" (11.9)
  when at least one candidate is evaluated; it downloads and leaves the dialog open. Escape = cancel.
- `ScoreRing({score, size})`: SVG ring filled by `score` percent with the whole number inside; the number is text, the
  SVG is `aria-hidden`. The ring colour never depends on the score.
- `RatingBars({ratings, categories, size, onSelect?})`: a row per category that has ratings: label, one segment per
  requirement sorted Met → Partly met → Not found, "`met` of `total`". Segment: Met = filled, Partly met = half filled,
  Not found = outline, each with `title` "`{requirement}: {rating}`". `size="large"` (panel): segments are buttons that
  call `onSelect(requirementId)`, with a legend. `size="small"` (card): no buttons, no legend.
- `lib/text.ts`: `charCount(text)` = code points (`[...text].length`, as Python counts, unlike `.length`);
  `meaningfulCharCount(text)` = code points that are not whitespace; `shorten(text, max)` = the first `max` code points.
- `lib/format.ts`: `formatNumber` (`en` grouping), `plural(n, word)`, `formatMegabytes(bytes)`, `formatTimeLeft(ms)`.

### 11.4 Session, routes, header

Routes: `/` → `HomePage`; `/s/:sessionId` → `SessionLayout` with `vacancy`, `requirements`, `resumes`, `results`
(index → `vacancy`); anything else → `/`.

- `stored-session.ts`: `localStorage` key `resume-screening.session`: `readStoredSession()`, `storeSession(id)`,
  `clearStoredSession()`. Only the id is stored.
- `HomePage`: a query (`["entry"]`, `gcTime: 0`, so React's double effects in development create one session): stored id
  → `GET /sessions/{id}`; 404 or no id → `POST /sessions`. Then `storeSession` and a `replace` navigation to
  `/s/{id}/vacancy`, or to `/s/{id}/requirements` when the session has requirements. An `ApiError` other than 404: the
  message and "Try again".
- `SessionLayout`: loads config and session (a centred spinner until both are there; an error → message and "Try
  again"), stores the id, renders `Header`, `InfoStrip` and the page. It also hosts `useEvaluationWatcher` (11.8) and
  `DraftsProvider`.
- **Reachable steps:** Vacancy always; Requirements and Resumes when `requirement_count > 0`; Results when also
  `resume_count > 0`. While `extracting`, only Vacancy. A URL of an unreachable step redirects to Vacancy. So a mutation that
  opens the next step awaits the refetch of `useSession` before it navigates.
- `Header`: name, `Stepper` (links; `aria-current="step"`; unreachable steps disabled), "Start over" (always
  available, also during an extraction or an evaluation).
- **Start over** (`useStartOver`): confirm "Start over?" / "The vacancy, requirements, resumes and scores will be
  deleted. This cannot be undone." / "Delete and start over", destructive, `offerCsv`; while extracting or evaluating the
  body also says "The running work will stop." Then `DELETE` (a 404 is fine),
  `POST /sessions`, remove all cached queries of the old session, store the new id, navigate to its Vacancy step.
  From the confirmation on, answers for the old session are ignored: its waiting extract request ends with
  `session_not_found`, which must open neither the expired dialog nor an error.
- **`InfoStrip`**, under the header on every step. Left: "**Use test data only.** Personal details are not hidden: resume
  text goes to the model provider as is." Right: "Session data will be deleted in **23 h 59 min**" (`title`: "Any action
  starts the 24 hours again", with the configured value).
- **Time left** (`activity.ts`): `markActivity()` stores `Date.now()`; `useTimeLeft(ttlMs)` re-renders every second and
  returns the milliseconds left. Each session request extends the session on the server (9.3), so the last answer is
  the right start. Format: `≥ 1 h` "23 h 59 min"; `< 1 h` "12 min"; `< 1 min` "20 s".
- In the last hour the strip turns to the warning colours and offers "Keep it" (refetches the session; toast "Session
  extended") and "Download CSV" when a candidate is evaluated.
- **Expired:** time left ≤ 0, or any `session_not_found` inside `SessionLayout` → `ExpiredDialog`: "The session has
  expired" / "Its data was deleted after 24 hours without activity. You can start with a new vacancy." with the only
  button "Start a new session" (clears the stored id and the cache, creates a session, navigates). It cannot be closed
  otherwise.
- `DraftsProvider`: browser-only state that survives a change of step: the vacancy draft `{name, text, file: {name, text} |
  null} | null` and the upload rows that are not on the server (11.7).
- **The vacancy draft also survives a reload** (`vacancy-draft-storage.ts`): `sessionStorage` key
  `resume-screening.vacancy-draft.{sessionId}`, written 300 ms after the last edit and on `pagehide`, read when `SessionLayout` mounts, removed
  after a successful extraction, by "Start over" and when the session has expired. `sessionStorage` and not `localStorage`: it belongs to one
  tab and disappears with it, so no text stays in the browser after the session. A failed write (quota) or unreadable
  content is ignored: the draft then lives in memory only. Resume texts are never stored in the browser (personal data).

### 11.5 Vacancy step

Draft = `drafts.vacancy ?? {name, text}` of the stored vacancy `?? ` empty. Any edit writes the whole draft.

- Editor: name input (`maxLength` from config, placeholder "Vacancy name (optional)"), text area, footer. The whole
  editor is a drop target for one file.
- Footer without a file: button "Upload a file" and "TXT, MD, PDF, DOCX, up to 5 MB". With a file: tag "Loaded from
  {name}" and "Remove file", which removes only the tag; the text stays (toast "File removed, the text stays"). Right:
  "3,240 / 10,000", in the error colours above the limit.
- Tag "Edited" when the text differs from the loaded file's text, or from the stored vacancy when requirements exist.
- **Loading a file:** the client checks extension and size first, then `POST /files/text`. A problem shows a message
  above the editor and leaves the text alone: "{file}: Format not supported.", "{file}: Larger than 5 MB.", "{file}: No
  text found." (`text_too_short`), otherwise the server's message. When the editor holds a different, non-blank text:
  confirm "Replace the current text?" / "The text from {file} will replace what is in the field now." / "Replace
  text". The name becomes the file name without extension, `_` and `-` as spaces, cut to the maximum. A text over the
  limit is loaded in full.
- The name of a stored vacancy is saved on blur (`PATCH vacancy`) when it differs; the answer's name is shown.
- **Hint next to the button** (`role="status"`, linked with `aria-describedby`); the button is disabled while a hint is shown:

  | Case | Hint |
  |---|---|
  | blank | "Paste the text or upload a file to continue." |
  | fewer meaningful characters than the minimum | "The text is too short. Add at least {n} characters." |
  | over the limit | "The text is {n} characters over the limit. Shorten it to continue." and the link "Cut the end" (`shorten`) |

- **One button:** "Extract requirements", or "Re-extract requirements" when requirements exist. In the second case it
  confirms first: "Replace all requirements?" / "The current requirements, including your edits and all scores, will be
  lost. Resumes stay." (while evaluating, add "The running evaluation will stop.") / "Re-extract", `offerCsv`.
- `useExtraction`: `PUT vacancy {name, text, replace: true}`, then `POST requirements/extract {replace: true}`. `replace` is always
  true because the UI has already asked. While it runs the editor is read-only and the button shows a spinner and
  "Extracting requirements". Success: drop the draft and its stored copy, refresh the session, go to Requirements, toast "{n} requirements
  extracted".
- Failure: an error notice with the server's message and "Your text is kept.", button "Try again" (the same action without a
  second question). A changed vacancy has already removed the old requirements; that is intended: a new text next to old
  requirements would mislead.
- **Reload during an extraction:** `useSession` reports `extracting`, the page shows the same running state and polls. When it
  turns false: requirements exist → go to Requirements; none → the failure notice with "The requirements could not be
  extracted.".

### 11.6 Requirements step

Three columns (Critical, Must have, Nice to have) with "`included` of `limit`" and an explanation with the weight from
config: "Decides the candidate's group and makes up 50% of the score." / "Expected skills, 35% of the score." / "A bonus,
15% of the score.".

- Notices above: the vacancy draft differs from the stored text → "The vacancy text was edited after these requirements
  were extracted." with "Open vacancy"; no critical requirement → "Nothing is critical yet, so candidates will be
  ranked by score only. Drag a requirement to Critical if candidates cannot do without it."
- **Card:** the text; "Quote not found" when `source` is `llm` and `quote_confirmed` is false; "Too long" when
  `text_too_long`; buttons "Details", "Edit", "Delete". A card below the line is dimmed; the line says "Not evaluated".
- **Details** open inside the card: Source ("LLM" / "Manual"); "Quote from the vacancy" when there is one, and for the
  "Quote not found" case "This quote is not in the vacancy text. Check the requirement."; Status ("Included in the
  evaluation" / "Not included, below the line"). One card is open at a time. No model name.
- **Edit / "+ Add requirement":** a dialog with a text area (`maxLength` from config) and "Save" / "Add". The edit dialog says
  "The source will change to Manual. The original quote stays in the details." An empty or unchanged text closes it
  without a request.
- **Delete:** confirm "Delete this requirement?" with its text. The only requirement: button disabled, tooltip "At least one
  requirement is needed".
- "To resumes" goes on. There is no save button: each change is stored at once.

**Board logic** (`board.ts`, pure):
```ts
type Board = Record<Category, RequirementOut[]>;
function toBoard(items: RequirementOut[]): Board;                                   // by category, in list order
function moveCard(board: Board, id: number, to: Category, index: number): Board;    // index in the target list without the card
function withIncluded(board: Board, categories: ConfigOut["categories"]): Board;   // included = index < limit
function toOrder(board: Board): RequirementsOrder;
function newlyIncluded(before: Board, after: Board): RequirementOut[];
function pushedOut(before: Board, after: Board): RequirementOut | undefined;        // was included, still exists, now is not
```

**Every change goes through `useRequirementChange().run({needsRating, apply})`:**
1. An evaluation is running → confirm "Evaluation is running: 7 of 20 done" / "Keep evaluating to get results for the
   current requirements first; this change is not applied. Or stop now and edit: finished ratings stay and no more
   tokens are spent." / confirm "Stop and edit", cancel "Keep evaluating". Confirmed → step 3.
2. Otherwise, `needsRating` and at least one candidate is evaluated → confirm "Candidates will need a new evaluation" / "This
   change adds something that has not been rated yet. Only the missing ratings will be requested. Download the current
   results first if you need them." / "Apply change", `offerCsv`.
3. `apply()`. The server stops a running evaluation itself (8.2).

`needsRating`: move or delete → some `newlyIncluded` requirement has `rated=false`; add → the target column has fewer
requirements than its limit; edit → the requirement is included.

All answers are `RequirementsOut` and go straight into the cache; then evaluation, resumes and results are
invalidated. Mutations of one session run one after another (`scope: {id: "requirements"}`). An error shows a toast
with the message and refetches the requirements. Toasts: a pushed-out card "“{text}” is now below the line"; an added one "Requirement
added", or "Added below the line. Drag it up to include it."; "Requirement deleted".

**Drag and drop:** one `DndContext` (`closestCorners`; `PointerSensor` with `activationConstraint: {distance: 5}` so that
clicks on the buttons work; `KeyboardSensor` with `sortableKeyboardCoordinates`), a `SortableContext` and a
`useDroppable` per column (an empty column accepts cards), a `DragOverlay` with a plain card. The board shown during a
drag is local state, changed in `onDragOver` when the card enters another column; cancel restores it. `onDragEnd`
computes the final board and calls `run`. If the user declines, the cached board is shown again. If not, the
new board is written to the cache at once (`withIncluded`) and `PUT order` is sent. The same board → no request. dnd-kit's screen reader
announcements name the requirement and the column.

### 11.7 Resumes step

- `DropZone`: a button that opens the file dialog (multiple) and accepts drops: "Drop files here or choose them" / "TXT, MD, PDF,
  DOCX, up to 5 MB and 10,000 characters each". Subtitle of the page: "Drop several files at once. You can add more later, only new
  ones will be evaluated."
- `useUpload().add(files: File[])` handles files one by one, in order; a second call joins the queue. Per file: client checks
  (extension, size) → `POST /files/text` → over the limit? → `POST resumes`. Rows that exist only in the browser are kept in
  `DraftsProvider`:
  ```ts
  type LocalFile = {key: string; name: string} & (
    | {state: "reading"} | {state: "too_long"; text: string; over: number}
    | {state: "duplicate"; of: string} | {state: "rejected"; reason: string})
  ```
- List: heading "Resumes" with "9 of 50", local rows first, then the server's resumes.

  | Row | Shown | Actions |
  |---|---|---|
  | reading | "Reading" with a spinner | – |
  | too long | "2,634 characters over" (warning) | "Shorten"; ✕ "Do not add" |
  | duplicate | "Same text as {filename}" (neutral) | ✕ "Dismiss" |
  | rejected | the reason (error): "Format not supported", "Larger than 5 MB", "No text found", "Limit of 50 resumes reached", else the server's message | ✕ "Dismiss" |
  | pending / processing / done / failed | "Ready" / "Evaluating" / "Evaluated" / "Evaluation failed" (`title` = the error); also "Shortened to 10,000 characters" when `shortened` | click on the name: panel with the text (11.9); ✕ "Remove", disabled while processing |

- **Too long:** nothing is cut without consent. Notice above the list: "{n} resumes over the 10,000 character limit. Shortening
  removes the end of the text, so anything written there will not be counted.", with "Shorten all" for more than one.
  "Shorten" sends `shorten(text, max)` with `shortened: true`. Next to the evaluate button: "{n} resumes will be skipped until
  you decide."
- One toast when the queue is empty: "27 added, 2 duplicates, 1 rejected, 1 too long" (only the non-zero parts).
- **Remove:** only an evaluated resume asks: "Remove {filename}?" / "The candidate's score will be lost." / "Remove". A 409
  `resume_processing` shows its message as a toast.
- **Buttons:** no resumes → "Evaluate resumes" disabled; running → "See progress"; pending or failed ones → "Evaluate {n} resumes";
  all done → "Re-evaluate all" (secondary) and "To results".

### 11.8 Evaluation

`useEvaluation()`:
- `start()`: `POST evaluation {restart: false}`, refresh the session's queries, go to Results.
- `restart()`: confirm "Evaluate everyone again?" / "All current scores will be deleted now and every resume will be sent to
  the model again." / "Re-evaluate all", `offerCsv`; then the same with `restart: true`.

`useEvaluationWatcher(id)` in `SessionLayout`, so it works on every step: when `done + failed` changes or `running` turns
false, it invalidates resumes and results. When `running` turns false after it was seen true: nothing left → toast
"All resumes evaluated"; failed ones → "Finished, {n} resumes failed"; only pending ones (a change stopped it) → no toast.

### 11.9 Results step and candidate panel

- Title = the vacancy name, or "Results" when it is empty; "Scores help you compare candidates. The decision is yours."; "Re-evaluate all" when nothing
  is running or waiting.
- **Running:** a box "Evaluating resumes", "{done} of {total} done", a progress bar (`role="progressbar"`). Candidates appear as
  they finish.
- **Not running, some not evaluated:** a box "{n} resumes not evaluated" with "Evaluate {n} resumes" ("Try again" when all of them
  failed) and a line per failed resume: file name and the server's error.
- **Three columns** by `group`: "All critical met" / "Every critical requirement is fully confirmed."; "Partly met" / "At least one
  critical requirement is only partly confirmed."; "Not met" / "At least one critical requirement was not found."; each with its count.
  Empty: "No candidates", or "Waiting for results" while running.
- No critical requirement is included → one list instead, with "There are no critical requirements, so candidates are
  ranked by score only."
- **Card** (a button that opens the panel): `rank` as sent by the server (it runs across the columns, as in the CSV), file name, `ScoreRing`,
  small `RatingBars`, tags "{n} quotes not confirmed" and "Shortened".
- **Panel** (shadcn Sheet, right): ring, file name, "Score 83.67, rank 2, all critical met"; tabs "Evaluation" and "Resume
  text". Evaluation: large `RatingBars` (a click scrolls to the requirement and highlights it), then per category
  each requirement with its rating ("Met" 2, "Partly met" 1, "Not found" 0), explanation, quote, and "This quote was not
  found in the resume" when `evidence_confirmed` is false; at the end "Evaluated by {model}". Resume text: "This exact text
  is sent to the model.", for a shortened one also "The file was longer, so only the first 10,000 characters are
  used.", then the text with its line breaks. From the Resumes step the panel opens on Resume text; a resume without a
  result has only that tab.
- **From a quote to the resume:** a quote with a known location (`useQuoteLocations`) is a button with the tooltip "Show in the resume". A
  click opens Resume text, scrolls the place to the middle and marks it (`<mark>` in `accent-soft`; the focus moves there). One quote is
  marked at a time; going back to Evaluation returns to the same scroll position. A quote without a location stays plain text. The
  offsets are code points: split the text with `Array.from`, never with string indexes.
- **Bottom:** "Results are kept for 24 hours after your last activity. Download them to keep a copy." and "Download CSV"
  (disabled without an evaluated candidate).
- **Download** (`results-file.ts`): `GET results.csv` as a blob, saved as `resultsFileName(vacancyName, now)` =
  `{name}_results_{YYYY-MM-DD}_{HH-mm}.csv` in local time; in the name every run of characters other than letters and digits
  (any alphabet) becomes `_`, trimmed; empty → `vacancy`. The file already names every requirement used (8.7).

### 11.10 Testing and CI

- **Vitest**, environment jsdom, `globals: false`. Coverage v8, `include: ["src/**/*.{ts,tsx}"]`, `thresholds: {100: true}`. Excluded:
  `src/main.tsx`, `src/api/schema.d.ts`, `src/components/ui/**`, `src/test/**`, test files. No ignore comments to reach
  the threshold.
- **MSW** (`setupServer` from `msw/node`) answers all requests; `listen({onUnhandledRequest: "error"})`, `resetHandlers` after each test.
  `test/factories.ts` has a builder per API type (`buildRequirement(overrides)` …) typed by the generated schema; tests refer to
  the built object. `test/render.tsx`: `renderApp(path)` with fresh providers and a memory router. Hooks and components are not mocked;
  exception: dnd-kit.
- Tests act like a user: find elements by role and visible text, use `user-event`. Time: fake timers for the countdown and polling.
- **Drag and drop:** jsdom has no layout, so `board.ts` is tested fully as pure logic, and the page test replaces `DndContext`
  with a stub that exposes its handlers and calls them. The real drag, by mouse and keyboard, is checked in a browser (Playwright MCP
  at the session review, later 11.11).
- **CI** (`.github/workflows/frontend-checks.yaml`, on pull requests to `master`): job `checks`: setup-node from `frontend/.nvmrc` with
  the npm cache, setup-uv, `uv sync --locked`, `npm ci`, `npm run api:types` + `git diff --exit-code src/api/schema.d.ts`,
  `npm run lint`, `npm run typecheck`, `npm run test`, `npm run build`. Job `e2e`: 11.11.
- Biome ignores `src/api/schema.d.ts` and `src/components/ui`.

### 11.11 End-to-end tests

Playwright (Chromium) against the real backend, a temporary SQLite file and a fake LLM given to `create_app` as both clients; no
provider is called. Own ports, so a running app and its database are never touched: backend 8010, frontend 5183 with
`BACKEND_URL=http://127.0.0.1:8010`. **The scenarios and the fake LLM's answers are not decided yet:** they are discussed with the
user after the screens are done, then written here before that session starts.

## 12. Running the services

`scripts/services.py` (standard library and `psutil`): `uv run python scripts/services.py {start|stop|status} [backend|frontend]`,
without a name both.

- Commands: backend `uv run uvicorn llm_resume_screening.api.app:create_app --factory --host 127.0.0.1 --port 8000` in the repository
  root; frontend `npm run dev` in `frontend/` (`npm` found with `shutil.which`, on Windows it is `npm.cmd`).
- `start`: runs the service in the background, detached from the terminal, with its output in `data/run/{name}.log`, and writes
  `data/run/{name}.json` `{pid, create_time}`. It then polls the service (`/api/config`; `/`) for up to 30 s: ready → prints the
  address, exit 0; the process ended or no answer → stops it, prints the last 20 log lines, exit 1. Already running → says so, exit 0.
- `stop`: stops the recorded process and its children (`psutil`: terminate, 5 s, kill), removes the file. It acts only when a process
  with this pid **and** `create_time` exists: a reused pid or another program on the port is never touched. Nothing recorded → "not
  running", exit 0.
- `status`: "running" with the address, or "stopped", per service.

`Makefile` (each target is one command, so it works in `cmd` and in `sh`):

| Target | Runs |
|---|---|
| `install` | `uv sync`; `npm --prefix frontend ci` |
| `start`, `stop`, `status` | `services.py` for both |
| `backend-start`, `backend-stop`, `frontend-start`, `frontend-stop` | `services.py` for one |
| `test` | `uv run pytest`; `npm --prefix frontend run test` |
| `lint` | `uv run pre-commit run --all-files`; `npm --prefix frontend run lint`; `npm --prefix frontend run typecheck` |
| `api-types` | `npm --prefix frontend run api:types` |

`README.md`: requirements (uv, Node 24, optionally make), installation, `.env` from `.env.example` with the two keys, start and stop of each
service with `make` **and** without it, the addresses, where the logs are, how to run the tests, what to do after a schema change (delete
`data/app.db`), the test-data-only warning.
