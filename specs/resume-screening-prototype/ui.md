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
  index.html  package.json  .nvmrc  biome.json  components.json  vite.config.ts (also the Vitest config)  dev-server.ts
  public/favicon.svg
  tsconfig.json  tsconfig.app.json  tsconfig.node.json  playwright.config.ts  e2e/
  src/
    main.tsx                    entry point: providers and <App/>
    index.css                   Tailwind import and design tokens (11.3)
    app/App.tsx                 routes (11.4)
    app/query-client.ts         createQueryClient()
    api/schema.d.ts             generated, never edited, not in git
    api/client.ts               openapi-fetch client, request()
    api/errors.ts               ApiError, toApiError
    api/types.ts                short names for generated types
    api/queries.ts              query keys and useQuery hooks
    session/                    HomePage, SessionLayout, Header, Stepper, InfoStrip, ExpiredDialog,
                                activity.ts, stored-session.ts, drafts.tsx, vacancy-draft-storage.ts, useStartOver.ts
    vacancy/                    VacancyPage, useExtraction.ts
    requirements/               RequirementsPage, Column, RequirementCard, RequirementDialog, VacancyPanel, board.ts,
                                useRequirementChange.ts
    resumes/                    ResumesPage, DropZone, FileRow, useUpload.ts
    results/                    ResultsPage, GroupColumn, CandidateCard, CandidatePanel, results-file.ts,
                                useEvaluation.ts
    components/                 ConfirmProvider, ScoreRing, RatingBars, Tag, Notice, SidePanel, QuoteText, MarkedText,
                                useQuoteMark.ts
    components/ui/              shadcn/ui output, not edited except for token classes
    lib/format.ts  lib/text.ts  lib/attempt.ts  lib/next-focus.ts
    test/setup.ts  test/server.ts  test/factories.ts  test/render.tsx
```
Tests sit next to the file they test (`board.ts` → `board.test.ts`). Path alias `@/` → `src/`. No comments in
`tsconfig*.json` (the `check-json` hook reads them). `strict` and `noUncheckedIndexedAccess` are on.

`npm run` scripts: `dev` (`vite`), `build` (`tsc -b && vite build`), `lint` (`biome check .`), `format` (`biome check
--write .`), `typecheck` (`tsc -b --noEmit`), `test` (`vitest run --coverage`), `test:unit` (`vitest run`), `test:watch` (`vitest`), `check` (lint,
typecheck, test), `api:types` (11.2; also run by `predev`, `pretypecheck`, `prebuild`), `e2e` (`playwright test`), `e2e:install` (its browser).

`dev-server.ts`: `devServer(env: Record<string, string>)` returns Vite's `server` options `{host: "127.0.0.1", port, strictPort: true, proxy:
{"/api": backend}}` from `FRONTEND_PORT` and `BACKEND_URL` with the defaults of 3.2 (`||`, so an empty value counts as missing).
`vite.config.ts` passes it `loadEnv(mode, <repository root>, ["BACKEND_URL", "FRONTEND_PORT"])`. `127.0.0.1` and not `localhost`: on Windows `localhost` tries IPv6 first and adds about
2 s to a new connection.

`index.html` links `/favicon.svg` (`public/favicon.svg`): a 32×32 rounded square filled with the gradient of `grad` (`#5b2bd9` → `#c4307a`), on it a
white document with a check mark in `#5b2bd9`. Drawn by hand, no dependency.

### 11.2 API access

- **The contract** between the two parts is `openapi.json` in the root of the repository, committed. The backend writes it, the frontend only reads
  it; neither writes into the other's folder or runs the other's tools.
- **Backend side.** `scripts/export_openapi.py <output path>` builds `create_app(Settings(_env_file=None,
  extraction_llm_api_key="unused", evaluation_llm_api_key="unused"))` and writes `app.openapi()` as JSON (indent 2,
  UTF-8). It starts nothing and reads no `.env`. The pre-commit hook `api-schema` runs it with `openapi.json` when a commit changes a Python file in
  `api/` or `domain/`; if the schema changed, the commit stops, and the file has to be added. By hand: `make api-schema`. A unit test compares the
  committed file with the app's schema, for a change from elsewhere or a skipped hook.
- **Frontend side.** `npm run api:types` = `openapi-typescript ../openapi.json -o src/api/schema.d.ts`. `predev`, `pretypecheck` and `prebuild` run it, so
  nobody has to remember it. `schema.d.ts` is gitignored. An API change that breaks the frontend fails its type check.
- `api/client.ts`: `createClient<paths>({baseUrl: window.location.origin})` (an absolute base: `fetch` in the tests
  rejects relative URLs). A middleware calls `markActivity()` (11.4) for every response to a path with
  `/sessions/{session_id}` whose status is neither 404 nor 5xx: the proxy itself answers 5xx while the backend is down, and then nothing
  was extended. The backend's own 5xx (a failed LLM call) is left out too; the refetch that follows it counts.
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
- **Query client** (`createQueryClient()`): `retry: false`, `refetchOnWindowFocus: false`, `staleTime: 0`;
  `networkMode: "always"` for queries and mutations: the backend is local, so requests go out also when the browser reports no network,
  instead of waiting without a word.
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
| `ink` / `muted` / `faint` | `#24123f` / `#655380` / `#776691` | text / secondary / dimmed (cards below the line, rank) |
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
  confirmLabel, cancelLabel = "Cancel", destructive = false, offerCsv = false, confirmOnEnter = true}`. `offerCsv` adds
  "Download CSV" (11.9) when at least one candidate is evaluated; it downloads and leaves the dialog open. Escape = cancel.
  **One question at a time:** a question asked while another is on the screen waits in a queue (in memory) and is shown after the answer; every
  promise is resolved. Option `endsSession = false`: confirming such a question ("Start a new screening?") answers all waiting ones with `false`,
  because they are about a session that goes away.
- **Enter in a question:** the focus starts on the confirm button, so Enter confirms; with `confirmOnEnter: false` it starts
  on the cancel button. It never starts on "Download CSV". `false` only where one Enter would lose much or cost money: "Start a new
  screening?", "Evaluation is running…" and "Evaluate everyone again?". A held key (`event.repeat`) presses nothing in a dialog, so the Enter
  that opened or answered one dialog cannot answer the next.
- `ScoreRing({score, size})`: SVG ring filled by `score` percent with the whole number inside; the number is text, the
  SVG is `aria-hidden`. The ring colour never depends on the score.
- `RatingBars({ratings, categories, size, onSelect?})`: a row per category that has ratings: label, one segment per
  requirement sorted Met → Partly met → Not found, "`met` of `total`". Segment: Met = filled, Partly met = half filled,
  Not found = outline, each with `title` "`{requirement}: {rating}`". `size="large"` (panel): segments are buttons that
  call `onSelect(requirementId)`, with a legend. `size="small"` (card): no buttons, no legend.
- `SidePanel({title, before?, details?, initialFocus?, finalFocus?, onClose, children})`: the sheet on the right with its header (`before` = the
  ring, the title, `details` = the line under it, "Close"). `CandidatePanel` and `VacancyPanel` use it.
- `QuoteText({text, title, place?, className?, onShow})`: the text in quotation marks; a button with the tooltip `title` when `place` is known,
  else plain text. `className` sets the background.
- `MarkedText({text, mark?, markRef})`: a text with its line breaks and at most one place in a `<mark>` (`accent-soft`). Offsets are code
  points: split the text with `Array.from`, never with string indexes.
- `useQuoteMark()`: `{mark, reveal, show(place?), cancel}`. `reveal` is the `ref` of the mark: after each `show(place)` it scrolls the mark to the
  middle and focuses it once. `show()` without a place removes the mark.
- Toasts are at the bottom left, so they never cover the side panel on a wide screen, nor its Close button on a narrow one.
- `lib/text.ts`: `charCount(text)` = code points (`[...text].length`, as Python counts, unlike `.length`);
  `meaningfulCharCount(text)` = code points that are not whitespace; `shorten(text, max)` = the first `max` code points.
- `lib/attempt.ts`: `attempt<T>(call: () => T): T | null` runs a call of the browser's storage; `null` when it throws (blocked or full).
- `lib/next-focus.ts`: `nextFocus(from: Element): () => void`, for an action that removes its own button. Called before the action, it picks where the focus goes:
  the first enabled `button` of the following `li` elements of the list, else of the preceding ones (nearest first), else the
  `[data-focus-fallback]` button of the same `section`, else that of the page. The returned function, called after the action, focuses it, but only when the focus is on
  `body` or still inside the old `li`: it never takes the focus from where the user went. A target that is gone → the fallback.
  Fallbacks: "+ Add requirement" of each column, the drop zone of the Resumes step.
- `lib/format.ts`: `formatNumber` (`en` grouping), `plural(n, word)`, `formatMegabytes(bytes)`, `formatTimeLeft(ms)`.

### 11.4 Session, routes, header

Routes: `/` → `HomePage`; `/s/:sessionId` → `SessionLayout` with `vacancy`, `requirements`, `resumes`, `results`
(index → `vacancy`); anything else → `/`.

- `stored-session.ts`: `localStorage` key `resume-screening.session`: `readStoredSession()`, `storeSession(id)`,
  `clearStoredSession()`. Only the id is stored. All three go through `attempt`: with blocked storage the app works, and `/` then always starts
  a new session.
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
- `Header`: the name "LLM-Assisted Resume Screening" (also the `<title>` of the page), `Stepper` (links; `aria-current="step"`;
  unreachable steps disabled), "New screening" (an outlined button with a plus icon, so it does not read as a title; always
  available, also during an extraction or an evaluation).
- **Every step opens at its top:** a change of step scrolls the window up. Only the browser's Back returns to the earlier position.
- **New screening** (`useStartOver`): confirm "Start a new screening?" / "The vacancy, requirements, resumes and scores will be
  deleted. This cannot be undone." / "Delete and start new", destructive, `offerCsv`, `confirmOnEnter: false`, `endsSession`; while extracting or evaluating the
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
- **Expired:** only the server decides. Any `session_not_found` inside `SessionLayout` → `ExpiredDialog`. When the time left is ≤ 0, the page asks
  for the session itself, because another tab may have extended it: found → the answer starts the countdown again (this extends the session, which is
  accepted: the tab is open and the data is there); `session_not_found` → the dialog; no answer or another error → no dialog, asked again every 10 s
  (`EXPIRY_CHECK_MS`), one request at a time.
- `ExpiredDialog`, by the time left when it opens: ≤ 0 → "The session has expired" / "Its data was deleted after 24 hours without activity. You can start with a
  new vacancy."; otherwise (deleted in another tab, or an old link) → "The session no longer exists" / "It has expired or was deleted. You can start with a
  new vacancy.". The text does not change while it is open. The only button "Start a new session" (clears the stored id and the cache, creates a session, navigates). It
  cannot be closed otherwise.
- **Files dropped beside a drop area** do nothing: `SessionLayout` cancels `dragover` and `drop` of files on `window` when no drop area has taken them, with
  `dropEffect = "none"`. Otherwise the browser may open the file in place of the app. Dragged text is left alone.
- `DraftsProvider`: browser-only state that survives a change of step: the vacancy draft `{name, text, file: {name, text} |
  null} | null` and the upload rows that are not on the server (11.7).
- **The vacancy draft also survives a reload** (`vacancy-draft-storage.ts`): `sessionStorage` key
  `resume-screening.vacancy-draft.{sessionId}`, written 300 ms after the last edit and on `pagehide`, read when `SessionLayout` mounts, removed
  after a successful extraction, by "New screening" and when the session has expired. `sessionStorage` and not `localStorage`: it belongs to one
  tab and disappears with it, so no text stays in the browser after the session. A failed write (quota) or unreadable
  content is ignored: the draft then lives in memory only. Resume texts are never stored in the browser (personal data).

### 11.5 Vacancy step

Draft = `drafts.vacancy ?? {name, text}` of the stored vacancy `?? ` empty. Any edit writes the whole draft.

- Editor: name input (`maxLength` from config, placeholder "Vacancy name (optional)"), text area, footer. The whole
  editor is a drop target for one file.
- Footer without a file: button "Upload a file" and "DOCX, MD, PDF, TXT, up to 5 MB" (the formats in the order of the config). With a file: tag "Loaded from
  {name}" and "Remove file", which removes only the tag; the text stays (toast "File removed, the text stays"). Right:
  "3,240 / 10,000", in the error colours above the limit.
- Tag "Edited" when the text differs from the loaded file's text, or from the stored vacancy when requirements exist.
- **Loading a file:** the client checks extension and size first, then `POST /files/text`. A problem shows a message
  above the editor and leaves the text alone: "{file}: Format not supported.", "{file}: Larger than 5 MB.", "{file}: No
  text found." (`text_too_short`), otherwise the server's message. When the editor holds a different, non-blank text:
  confirm "Replace the current text?" / "The text from {file} will replace what is in the field now." / "Replace
  text". The name becomes the file name without extension, `_` and `-` as spaces, cut to the maximum. A text over the
  limit is loaded in full.
- **A file that is read too late** changes nothing and asks nothing. A newer file was chosen → silent. The step was left (checked after reading and again after
  the question) → toast "{file} was not loaded because you left the step", also when reading failed; silent when an extraction has started or the session ended.
  Another browser tab in front is not leaving the step.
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
  turns false: `extraction_failed` or no requirements → the failure notice with "The requirements could not be extracted."; otherwise → go to
  Requirements. The notice is also there when the page is opened with `extraction_failed` and nothing is running (it failed during the reload).
  The message of an extraction this page started comes first. Known limit: a backend restarted during the re-extraction of an unchanged vacancy looks like a success.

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
- **From a quote to the vacancy:** the quote in the details is a `QuoteText` with the tooltip "Show in the vacancy" when the card has a
  `quote_place`. A click opens the vacancy panel with the place marked, in the middle and focused. A quote without a place stays plain text.
- **"Show vacancy"** (secondary button, right of the page title; under it on a narrow screen) opens the same panel at the start of the text, without a mark.
- **Vacancy panel** (`VacancyPanel({sessionId, mark?, markRef, opener, onClose})`, a `SidePanel`): title = the vacancy name, or "Vacancy" when it is empty;
  "The requirements were extracted from this text."; then the stored text (`useVacancy`), read-only. It is never the draft: the quotes
  come from the stored text, and the notice above already says that the draft differs. Loading → spinner; an error → its message with "Try again".
  Closing returns the focus to the button that opened the panel (`opener`, given to the dialog as `finalFocus`: a mark can take the focus
  before the dialog remembers where it was), and the card stays open.
- **Edit / "+ Add requirement":** a dialog with a text area (`maxLength` from config) and "Save" / "Add". The edit dialog says
  "The source will change to Manual. The original quote stays in the details." An empty or unchanged text closes it
  without a request. **It closes only once the change is stored.** Until then (question of the change, request) the text is read-only, the buttons are disabled, the
  submit button has a spinner, and neither Escape nor a click outside closes it. Declined → it stays with the text. An error → it stays with the text and
  the message under the field (`role="alert"`, gone with the next edit), without a toast. A text over the limit (an old card "Too long") → "{n} characters over the limit" in the
  error colours in place of "Up to {max} characters", and the submit button and Enter do nothing. Enter does the same as "Save" / "Add"; Shift+Enter starts a new line. An Enter that is held or that ends an
  input method composition (`isComposing`) does not submit.
- **Delete:** confirm "Delete this requirement?" with its text. The only requirement: button disabled, tooltip "At least one
  requirement is needed". After a deletion the focus goes on with `nextFocus` (11.3).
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
   tokens are spent." / confirm "Stop and edit", cancel "Keep evaluating", `confirmOnEnter: false`. Confirmed → step 3.
2. Otherwise, `needsRating` and at least one candidate is evaluated → confirm "Candidates will need a new evaluation" / "This
   change adds something that has not been rated yet. Only the missing ratings will be requested. Download the current
   results first if you need them." / "Apply change", `offerCsv`.
3. `apply()`. The server stops a running evaluation itself (8.2).

`run` reads the evaluation status from the query cache when it is called, never from the render in which the action began: "Delete this requirement?" may have
been open for a while. For the same reason `remove` reads the requirements from the cache after its question. Types:
```ts
type ChangeResult = "applied" | "declined" | ApiError;
interface RequirementChange { needsRating: boolean; apply: () => Promise<ApiError | null> }
run(change: RequirementChange): Promise<ChangeResult>;             // a status that cannot be loaded → its ApiError
save(change: RequirementSave): Promise<ApiError | null>;           // useRequirementSave: resolves with the server's answer, shows no error itself
add(...), edit(...): Promise<ChangeResult>;                        // the dialog shows the error
move(before, after): Promise<boolean>;                             // applied or not, without waiting for the server
```

`needsRating`: move or delete → some `newlyIncluded` requirement has `rated=false`; add → the target column has fewer
requirements than its limit; edit → the requirement is included.

All answers are `RequirementsOut` and go straight into the cache; then evaluation, resumes and results are
invalidated. Mutations of one session run one after another (`scope: {id: "requirements"}`). An error refetches the
requirements; its message is a toast after a move or a deletion, and in the dialog after an addition or an edit. Toasts: a pushed-out card "“{text}” is now below the line"; an added one "Requirement
added", or "Added below the line. Drag it up to include it."; "Requirement deleted".

**Drag and drop:** one `DndContext` (`closestCorners`; `PointerSensor` with `activationConstraint: {distance: 5}` so that
clicks on the buttons work; `KeyboardSensor` with `sortableKeyboardCoordinates`), a `SortableContext` and a
`useDroppable` per column (an empty column accepts cards), a `DragOverlay` with a plain card. The board shown during a
drag is local state, changed in `onDragOver` when the card enters another column; cancel restores it. `onDragEnd`
computes the final board and calls `run`. If the user declines, the cached board is shown again. If not, the
new board is written to the cache at once (`withIncluded`) and `PUT order` is sent. The same board → no request. dnd-kit's screen reader
announcements name the requirement and the column.

### 11.7 Resumes step

- `DropZone`: a button that opens the file dialog (multiple) and accepts drops: "Drop files here or choose them" / "DOCX, MD, PDF,
  TXT, up to 5 MB and 10,000 characters each". Subtitle of the page: "Drop several files at once. You can add more later, only new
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
  | too long | "2,634 characters over", "1 character over" (warning) | "Shorten"; ✕ "Do not add" |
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
- After "Shorten", "Shorten all", "Do not add", "Dismiss" and "Remove" the focus goes on with `nextFocus` (11.3).
- **Buttons**, in this order, the last one primary and the others secondary; n = resumes that are not `done` (failed ones too):

  | State | Buttons |
  |---|---|
  | no resumes | "Evaluate resumes", disabled |
  | running | "See progress" (goes to Results) |
  | none done | "Evaluate {n} resumes" |
  | some done, some not | "To results", "Re-evaluate all", "Evaluate {n} resumes" |
  | all done | "Re-evaluate all", "To results" |

  "Evaluate {n} resumes" asks only for what is missing; "Re-evaluate all" covers every resume, the new ones too (11.8).

### 11.8 Evaluation

`useEvaluation()`:
- `start()`: `POST evaluation {restart: false}`, refresh the session's queries, go to Results.
- `restart()`: confirm "Evaluate everyone again?" / "All current scores will be deleted now and every resume will be sent to
  the model again." / "Re-evaluate all", `offerCsv`, `confirmOnEnter: false`; then the same with `restart: true`.

`useEvaluationWatcher(id)` in `SessionLayout`, so it works on every step: when `done + failed` changes or `running` turns
false, it invalidates resumes and results. When `running` turns false after it was seen true: resumes still
waiting (`pending + processing > 0`: a change or a rate limit stopped it) → no toast, also when others failed; else failed ones → "Finished, {n} resumes
failed"; else "All resumes evaluated".

### 11.9 Results step and candidate panel

- Title = the vacancy name, or "Results" when it is empty; "Scores help you compare candidates. The decision is yours."; "Re-evaluate all" when nothing
  is running and at least one candidate is evaluated, also next to the box of the resumes not evaluated.
- **Running:** a box "Evaluating resumes", "{done} of {total} done", a progress bar (`role="progressbar"`). Candidates appear as
  they finish. The last status request failed → above the box an error notice "{message} The progress may be out of date." and no spinner in the box; the polling goes
  on, and the notice goes with the next answer. Not for `session_not_found` (11.4 has the dialog).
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
  result has only that tab. The results failed to load → Resume text shows the error with "Try again" above the text.
- **From a quote to the resume:** a quote with a known location (`useQuoteLocations`) is a button with the tooltip "Show in the resume". A
  click opens Resume text, scrolls the place to the middle and marks it (`<mark>` in `accent-soft`; the focus moves there). One quote is
  marked at a time; going back to Evaluation returns to the same scroll position. A quote without a location stays plain text.
- **Bottom:** "Results are kept for 24 hours after your last activity. Download them to keep a copy." and "Download CSV"
  (disabled without an evaluated candidate).
- **Download** (`results-file.ts`): `GET results.csv` as a blob, saved as `resultsFileName(vacancyName, now)` =
  `{name}_results_{YYYY-MM-DD}_{HH-mm}.csv` in local time; in the name every run of characters other than letters and digits
  (any alphabet) becomes `_`, trimmed; empty → `vacancy`. The file already names every requirement used (8.7).

### 11.10 Testing and CI

- **Vitest**, environment jsdom, `globals: false`. Coverage v8, `include: ["src/**/*.{ts,tsx}", "dev-server.ts"]`; the threshold is set in CI (13.1). Test files:
  `src/**/*.test.{ts,tsx}` and `dev-server.test.ts`, which also compares the frontend section of `.env.example` with the defaults. Excluded:
  `src/main.tsx`, `src/api/schema.d.ts`, `src/components/ui/**`, `src/test/**`, test files. No ignore comments to reach
  the threshold.
- **MSW** (`setupServer` from `msw/node`) answers all requests; `listen({onUnhandledRequest: "error"})`, `resetHandlers` after each test.
  `test/factories.ts` has a builder per API type (`buildRequirement(overrides)` …) typed by the generated schema; tests refer to
  the built object. `test/render.tsx`: `renderApp(path)` with fresh providers and a memory router. Hooks and components are not mocked;
  exception: dnd-kit.
- Tests act like a user: find elements by role and visible text, use `user-event`. Time: fake timers for the countdown and polling.
- **Drag and drop:** jsdom has no layout, so `board.ts` is tested fully as pure logic, and the page test replaces `DndContext`
  with a stub that exposes its handlers and calls them. The real drag, by mouse and keyboard, is covered by 11.11.
- **CI**, on pull requests to `master`, one workflow per kind of check:

  | Workflow in `.github/workflows/` | Job | Runs |
  |---|---|---|
  | `frontend-lint.yaml` | `frontend-lint` | `npm run lint`, `npm run typecheck` |
  | `frontend-tests.yaml` | `frontend-unit-tests` | `npm run test`; uploads the coverage report, kept for 1 day |
  | | `frontend-coverage` | `frontend-coverage-check.yaml` |
  | `e2e-playwright.yaml` | `e2e-playwright` | 11.11; it also builds the frontend, so there is no separate build |

  All workflows of the project and the coverage thresholds: 13.1.
- Biome ignores `src/api/schema.d.ts` and `src/components/ui`.

### 11.11 End-to-end tests

Playwright (Chromium only) against the backend's Docker image, a fake LLM provider and the built frontend; no real provider is called. They need
Node and Docker, not Python. They cover **only what
no other test can see**: the frontend and the backend together, real layout and scrolling, a real download, a connection cut by a reload.
Everything else stays in Vitest and in the backend tests; a new scenario needs such a reason.

| File in `e2e/` | Scenario | What it proves |
|---|---|---|
| `main-path.spec.ts` | Vacancy file → requirements → two resumes chosen at once → evaluation → both candidates in their groups with rank and score → a quote of the best one → CSV | the whole flow; the quote is marked with its exact text and visible on the screen, with an emoji and a long text before it (offsets are code points); the file has its name and both candidates |
| `drag.spec.ts` | A card dragged to another column by mouse, another one by keyboard, then a reload | the real drag; both cards are in their new columns after the reload. The session is prepared through the API |
| `reload.spec.ts` | Text typed and the page reloaded at once; then an extraction started and the page reloaded while it runs | the text is still there; the server finishes the extraction although the request was cut, and the page goes to Requirements |

**Fake LLM** (`e2e/fake-llm.ts`): an HTTP server on `node:http` without new dependencies, started as `node e2e/fake-llm.ts <port> <host>` (Node runs
TypeScript itself). The backend reaches it through its own provider client, only the base URL differs. The answers follow the text, so the tests
alone hold the data:
- `GET` on any path: 200 with an empty body, for Playwright's start check.
- `POST` on any path (the backend calls `/chat/completions`): the prompt is the content of the last message. The answer is a `chat.completion` with `id`, `object`,
  `created`, the `model` of the request and one choice: `finish_reason: "stop"` and the JSON below as the message's `content`.
- Extraction, when the prompt has no `<resume>` block: `{critical, must_have, nice_to_have}`, each a list of `{quote, text}`. A line of the `<vacancy>` block
  `Critical: X`, `Must have: X` or `Nice to have: X` gives a requirement of that category with text `X` and the whole line as the quote; other
  lines give nothing.
- Evaluation, when it has one: `{ratings: [{requirement_id, quote, explanation, rating}]}` for the JSON list in the line after `Requirements:`. The first
  resume line that contains the requirement's text (case matters) → rating 2, that line as the quote, "Stated directly."; no such line → rating
  0, quote `null`, "Not mentioned.".
- It answers at once. Only a vacancy with `[slow]` is extracted after 2 s, so that a reload can fall into it.

The integration tests of the backend keep `FakeLlmClient`: it runs in the same process, and a test scripts each answer, error and delay.

**Servers:** Playwright starts three, on own ports, so a running app and its database are never touched. The ports are constants of
`playwright.config.ts`, not settings. `reuseExistingServer: false`: a taken port is an error, not a test of an old build.

| Server | Port | Command |
|---|---|---|
| Fake LLM | 8011 | `node e2e/fake-llm.ts 8011 <host>`; host `0.0.0.0` on Linux, where the container comes in through Docker's bridge, else `127.0.0.1` |
| Backend | 8010 | `docker run --rm --name resume-screening-e2e --add-host host.docker.internal:host-gateway -p 127.0.0.1:8010:8000 -e … resume-screening-e2e` |
| Frontend | 5183 | `npx vite build && npx vite preview --port 5183` with `BACKEND_URL=http://127.0.0.1:8010` (Vite refuses a second dev server of the project, a preview it does not) |

- The `-e` flags are both `*_LLM_BASE_URL=http://host.docker.internal:8011` and both `*_LLM_API_KEY=unused`; all else has its default. `.env` is never read.
- There is no volume: the database is in the container and goes with it.
- `package.json`: `"pree2e": "docker rm -f resume-screening-e2e && docker build -t resume-screening-e2e .."`; npm runs it before `e2e`. It is not part of
  Playwright's command, so the build counts towards none of its time limits, and a container left by a killed run cannot block the port.
- `globalTeardown: "./e2e/teardown.ts"`: its default export runs `docker rm -f resume-screening-e2e` with `execSync`. Without it the container
  outlives the run on Windows, where Playwright ends only the Docker client.

**Speed and stability:**
- Tests run in parallel; each has its own browser context and session and depends on no other test.
- No fixed waits (`waitForTimeout`): only web-first assertions and waits for a response or a download.
- Elements are found by role, label and text, as in 11.10.
- No retries, so that an unstable test is seen. A trace is kept only for a failed test.

**CI:** a separate workflow `.github/workflows/e2e-playwright.yaml` on pull requests to `master`: Node, `npm ci`, the browser, `npm run e2e`; no Python and no uv. The test run stops after 2 minutes
(`globalTimeout`, so that the report is still written), the job after 3 (13.1). Only on failure it uploads the HTML report, which holds the traces, for 3 days.

## 12. Running the services

The containers, the local commands and the health endpoint: [`dockerization`](../dockerization/SPEC.md), sections 2 to 6.

`Makefile` (every line is one command that works in `cmd` and in `sh`):

| Target | Runs |
|---|---|
| `help` (also without a target) | the list of targets |
| `install` | `uv sync`; `uv run pre-commit install` for the two hook types; `npm --prefix frontend ci`; `npm --prefix frontend run e2e:install` |
| `start`, `stop` for both services; `start-*`, `stop-*`, `dev-*` for one | `dockerization` 6.1 |
| `test-unit`, `test-integration` | `uv run pytest -m unit`, `-m integration` |
| `test-unit-cov`, `test-integration-cov` | the same with `--cov` |
| `test-ui`, `test-ui-cov` | `npm --prefix frontend run test:unit`; `npm --prefix frontend run test` |
| `test-ui-e2e` | `npm --prefix frontend run e2e` |
| `pre-commit` | `uv run pre-commit run --all-files` |
| `lint-ui` | `npm --prefix frontend run lint`; `npm --prefix frontend run typecheck` |
| `api-schema` | `uv run python scripts/export_openapi.py openapi.json` |

`README.md`: what the application does, requirements, `.env` with the two keys, run with Docker, local development, tests and checks, the
test-data-only warning. Every `make` target is also given as a plain command.
