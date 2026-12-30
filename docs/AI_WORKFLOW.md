# AI-Assisted Development Workflow

Personal SOP for Claude Code. Nine stages; every stage starts from files, not chat memory.

## Model Roles

| Role | Model | Used for |
|---|---|---|
| **Planner** | Opus | Stages 2, 3, 5, 7 (design, decomposition, audits) |
| **Executor** | Sonnet | Stages 1, 4, 6, 8, 9 (context, implementation, fixes, cleanup, PR) |
| **Orchestrator** | Opus | Stages 4, 6, 8, optionally: delegates sessions to executors and reviews them |

Update this table when models change; stages below refer to roles.

## Conventions

- Specs: `docs/specs/<feature>/SPEC.md` (a large spec splits into part files in the same directory, listed in its index; section numbers stay global); context: `docs/specs/<feature>/CONTEXT.md`; plans: `docs/plans/<feature>/PLAN.md` (one per feature: shared rules plus an index of blocks; each block's sessions live in `docs/plans/<feature>/<block>.md`, numbered within the block). `<feature>` and `<block>` are kebab-case.
- Deferred work, debt and open questions of any stage go to `docs/specs/backlog/SPEC.md`. A completed plan is history: the spec holds the current state.
- One block = one branch: `feat/<feature>-<block>`.
- Every stage runs in a **fresh session (`/clear`)** except Stage 1 and 2, which share the briefing context.
- Each stage lists `Reads` / `Writes`. If a needed fact isn't in those files, it doesn't exist.
- All work follows `CLAUDE.md`: TDD (red → green → refactor), `uv` only, quality gates.

## Pipeline

### 1. Context Initialization (Executor)
- **Existing docs:** summarize into a lean context file.
- **From scratch:** brief scoping discussion: core idea, boundaries, non-goals.
- **Reads:** existing requirements/docs. **Writes:** `CONTEXT.md`.
- **Output:** context artifact + short summary.

### 2. Architecture & Specification (Planner, Plan Mode)
- Inspect existing codebase interfaces and `CONTEXT.md`.
- Technical briefing to lock in: architecture, module boundaries, exact file paths, classes, method signatures, data models, error contracts, settings/env vars. The executor must make zero architectural guesses.
- **Reads:** `CONTEXT.md`, relevant code. **Writes:** `SPEC.md`.
- **Output:** detailed `SPEC.md` + short summary.

### 3. Block Decomposition (Planner, fresh, Plan Mode)
- Split `SPEC.md` into independent blocks; note block order and dependencies.
- Per block: create branch, commit a plan split into atomic sessions (15–25 min each).
- Each session uses the **session template** (below) and carries `- [ ] Done` and `- [ ] Approved`.
- **Reads:** `SPEC.md`. **Writes:** the block's file `docs/plans/<feature>/<block>.md` and its row in the `PLAN.md` index (committed on its block branch).
- **Output:** committed block plan + short summary.

### 4. Atomic Execution (Executor, fresh per session)
- One session at a time, strictly per plan and TDD rules. Show the test failing first.
- Fast gate before commit: `uv run pre-commit run --all-files` + relevant unit tests.
- Commit once per session. Claude ticks **Done** only.
- **Human** reviews the diff and ticks **Approved** after each session, or at checkpoints the human designates (e.g. batch 2–3 low-risk sessions). Sessions past a checkpoint don't start until it is approved.
- **Reads:** `PLAN.md`, the session's files, `SPEC.md` sections cited. **Writes:** code, tests, checkbox.
- **Output:** clean session commit + short summary.

#### Orchestrated execution (optional)
Once the block's sessions are written in `PLAN.md`, a fresh Opus session can run Stage 4 (and 6, 8) by delegating each session to a `plan-implementer` subagent (`.claude/agents/plan-implementer.md`, Sonnet) instead of you starting one fresh executor per session.
- **Run it in the main session.** Subagents cannot spawn subagents. The orchestrator does not write code itself.
- **Ask first.** Before the first session, the orchestrator asks you how to proceed: **(a)** wait for your **Approved** after each session, or **(b)** run its batch and wait for your approval once, after all of it. It does not start without an answer.
- **Per session:** spawn one fresh `plan-implementer` for that session only. Review its session report and the commit against the session's acceptance criteria and `SPEC.md`: tests were seen red first, the gates ran, nothing outside "Files to touch" changed. Then give you a short review: what changed, tests added, deviations, risks, verdict. Tick **Done** only; **Approved** stays yours.
- **Stop instead of continuing** when the spec looks wrong (spec-drift rule), the subagent returns a blocker, or the review finds a defect.
- **Cap: one orchestrator runs at most 3 sessions.** After the third it writes a short handoff (sessions done, open issues, next session number) and ends. `/clear`, then start a fresh orchestrator for the next batch; state lives in `PLAN.md`.
- Stage 5's audit stays a separate fresh session, and the Stage 5 to 6 loop cap still applies.

> **Spec-drift rule:** if the spec is wrong or ambiguous, stop. Amend `SPEC.md` in its own commit (and update plan/tests), then continue. Never improvise around it.

### 5. Deep Testing & Functional Audit (Planner, fresh)
- Audit the completed block against `SPEC.md`; probe edge cases (empty, boundary, error, other kinds).
- **Pure audit: do not edit code or tests.** Run existing tests and probe by reading and reasoning.
- Append one fix session per defect to `PLAN.md`, each naming the exact failing test case(s) to write first (inputs, expected result, target test file).
- **Reads:** `SPEC.md`, `PLAN.md`, block diff. **Writes:** fix sessions in `PLAN.md` only.
- **Output:** short defect report + updated plan.

### 6. Bug Fixing (Executor, fresh)
- Execute the fix sessions: write the specified failing tests first and show them red, then the minimal fix to green; commit each fix. Human approves as in Stage 4.
- **Loop cap:** Stages 5→6 repeat at most **2 times**; then escalate to the human.

### 7. Code Style & Readability Review (Planner, fresh)
- Review `git diff <base>` for readability, smells, modularity, complexity and style rules.
- **Skip** for small blocks (diff under ~150 lines) unless the human asks.
- **Reads:** diff, `CLAUDE.md`. **Writes:** cleanup sessions in `PLAN.md`.
- **Output:** updated plan with refactor/cleanup sessions.

### 8. Refactoring & Cleanup (Executor, fresh)
- Execute the cleanup sessions with tests green throughout; commit each. Skipped if Stage 7 was skipped.

### 9. History Cleanup, PR & Merge (Executor → Human)
1. **Clean up the history, without squashing the block:** docs commit(s) first, then one conventional commit per session (fold later fixes into the commit they belong to), last a commit with the Done/Approved ticks. If already pushed, rewrite only your own branch with `--force-with-lease`; never rewrite shared history.
2. **Gates, in order:** `uv run pre-commit run --all-files` → `uv run pytest -m unit` → `uv run pytest -m integration`. Also verify `.env.example` matches settings fields and specs are in sync.
3. Push, open PR with the body built from `.github/pull_request_template.md` (headings kept, boxes unticked, summary under "Technical implementation details").
4. After every push: `gh pr checks <number> --watch` until green; fix and re-push on failure. Never report "pending".
5. **Human:** final review and merge.

## Block Definition of Done

- [ ] All sessions `Done` and `Approved`
- [ ] No open defects from Stage 5; no open cleanup from Stage 7
- [ ] `SPEC.md`, `PLAN.md`, `.env.example` match the code
- [ ] Local gates green; PR checks green
- [ ] Human merged

## Quick Rules & Prompt Cheatsheet

### Rules
- **`/clear` between every stage and every session.** State lives in files.
- Planner designs and audits; Executor implements. Never let the Executor redesign.
- Prefer tokensave tools over Explore agents for code research.
- Never delete or weaken a test to get green. Say so when a test changes with the spec.
- Comments/docstrings: ≤3 lines, no volatile specifics; point to the SPEC.

### Session template (in `PLAN.md`)
```
### Session N: <title>
- Goal:
- Files to touch:
- Tests to write first (red):
- Acceptance criteria:
- Out of scope:
- [ ] Done
- [ ] Approved
```

Prompts are ordered by stage. Placeholders: `<feature>`, `<block>`, `<base>`, `<N>`.

### Onboarding / Briefing (any time, before Stage 2)
```
Do not edit anything. Use tokensave (context/search) to brief me on <area>:
entry points, public interfaces, data models, error handling, test layout, and
conventions to follow. Cite file:line. List open questions and risks. Under
one page.
```

### Stage 1 — Context Initialization
```
Do not modify code. If requirements/docs exist, read <paths> and summarize them
into docs/specs/<feature>/CONTEXT.md: core goal, constraints, public interfaces,
non-goals, open questions. If starting from scratch, ask me a brief scoping Q&A
(max ~5 questions) first, then write the same file. Output the file and a short
summary.
```

### Stage 2 — Architecture & Specification (Plan Mode)
```
Plan Mode. Read docs/specs/<feature>/CONTEXT.md and inspect existing public
interfaces (use tokensave). Brief me, then lock in: architecture, module
boundaries, exact file paths, classes, method signatures, data models, error
contracts, settings/env vars. The Executor must make zero architectural
guesses. Write docs/specs/<feature>/SPEC.md and output a short summary.
```

### Stage 3 — Block Decomposition (Plan Mode)
```
Plan Mode. Read docs/specs/<feature>/SPEC.md only. Split it into independent blocks
(order + dependencies). For each block: create branch feat/<feature>-<block>,
write docs/plans/<feature>/PLAN.md as atomic sessions (15–25 min each) using
the session template, with Done/Approved checkboxes. Commit the plan on that
branch. Do not write code. Summarize blocks and session counts.
```

### Stage 4 — Session Execution
```
Read docs/plans/<feature>/PLAN.md and execute Session <N> only. Follow CLAUDE.md TDD:
write the tests, run them and show them failing for the right reason, then the
smallest code to pass, then refactor. Stay inside "Files to touch"; if the spec
looks wrong, stop and tell me. Run the fast gate, commit, tick Done only.
```

### Stage 4 — Orchestrated Execution (Opus, main session)
```
Do not write code yourself. Read CLAUDE.md, docs/specs/<feature>/SPEC.md and
docs/plans/<feature>/PLAN.md. First ask me: approve after each session, or once after
all of them? Then, for sessions <N>..<M> (at most 3), spawn a fresh plan-implementer
for one session at a time, naming the plan and the session. Review its report and
commit against the session's acceptance criteria and the SPEC, give me a short
review, tick Done only. Stop on spec drift, a blocker, or a defect. After the last
session write a handoff: sessions done, open issues, next session number.
```

### Stage 5 — Adversarial Code & Test Review
```
Fresh eyes. Review <block diff> against docs/specs/<feature>/SPEC.md. Assume it is
wrong. Hunt for: spec deviations, missed edge cases (empty, boundary, error,
other kinds), weak or tautological tests, untested branches. Do NOT edit code
or tests. For each defect, append a fix session to PLAN.md naming the
exact failing test cases to write first (inputs, expected result, test file).
Output a short defect report.
```

### Stage 6 & 8 — Fix / Cleanup Session Execution
```
Read docs/plans/<feature>/PLAN.md and execute fix/cleanup Session <N> only.
Stage 6 (fix): write the specified failing test first, show it failing for the
expected reason, apply the minimal fix to pass, run the fast gate.
Stage 8 (cleanup): refactor strictly within the session's scope, keeping all
tests green. Commit and tick Done only. If the spec looks wrong, stop and tell me.
```

### Stage 7 — Code Style & Readability Review
```
Fresh eyes. Review `git diff <base>` against CLAUDE.md (style, complexity,
modularity, readability, reuse-before-adding). Do NOT edit code. Flag smells,
duplication, over-long or deeply nested functions, unclear names. Append
cleanup sessions (session template, behavior-preserving, tests stay green) to
docs/plans/<feature>/PLAN.md. Output a short summary.
```

### Stage 9 — History Cleanup, Gates & PR
```
Clean up the history without squashing the block: docs commit(s) first, one
conventional commit per session, last the Done/Approved ticks. Then run in order:
`uv run pre-commit run --all-files`, `uv run pytest -m unit`,
`uv run pytest -m integration`; fix any failure first. Verify .env.example and
SPEC.md match the code. Push, open the PR with the body built from
.github/pull_request_template.md (headings kept, boxes unticked), then run
`gh pr checks <number> --watch` until green. Do not merge.
```
