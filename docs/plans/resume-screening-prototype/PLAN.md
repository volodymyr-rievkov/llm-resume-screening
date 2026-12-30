# PLAN: Resume screening prototype

> **Completed: every session is done and approved.** This file is history, not a source of truth. The current state is in
> [the spec](../../specs/resume-screening-prototype/SPEC.md); sections, texts and names cited here are those of the time of the work and may have changed since.
> What was suggested or deferred along the way is in the [backlog](../../specs/backlog/SPEC.md).

Spec: `docs/specs/resume-screening-prototype/SPEC.md` and the part files its index lists (cited as "SPEC §N"; section
numbers are global). The SPEC is the source of truth for every
name, signature, text and rule; this plan only orders the work. If the SPEC is wrong or silent, stop and report.

## How to execute

- One block = one branch `feat/resume-screening-prototype-<block>`, created from `master` after the previous block
  is merged. Blocks run in order: `core` → `llm` → `backend` → `backend-fixes` →
  `ui`.
- One session = one commit. Follow CLAUDE.md: tests first and seen red, `mocker.patch.object`, factories via
  `XFactory.build(...)`, fixtures in the nearest `conftest.py`, no real network, clock or sleep in unit tests.
- Unit tests mirror `src/` under `tests/unit/` (e.g. `src/llm_resume_screening/domain/scoring.py` →
  `tests/unit/llm_resume_screening/domain/scoring_test.py`). Every session keeps the coverage of `src` at the CI thresholds (SPEC §13.1).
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

## Blocks

Each block's sessions live in their own file in this directory. "Session <block> <N>" means session N of
that block's file. Read this file first, then the block file of the session.

| Block | File | Contents |
|---|---|---|
| `core` | [`core.md`](core.md) | Foundation: dependencies, test infrastructure, settings, domain, text processing. Branch `feat/resume-screening-prototype-core`. |
| `llm` | [`llm.md`](llm.md) | LLM client, schemas, prompts and the two validation loops. Branch `feat/resume-screening-prototype-llm`. |
| `backend` | [`backend.md`](backend.md) | Storage, services, runner and HTTP API. Branch `feat/resume-screening-prototype-backend`. |
| `backend-fixes` | [`backend-fixes.md`](backend-fixes.md) | Code review fixes, editable requirements without approval, evaluation of missing ratings only. Branch `feat/resume-screening-prototype-backend-fixes`. |
| `ui` | [`ui.md`](ui.md) | React frontend with the backend changes it needs, end-to-end tests, commands and README. Branch `feat/resume-screening-prototype-ui`. |
