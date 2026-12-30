# PLAN: Dockerization

> **Completed: every session is done and approved.** This file is history, not a source of truth. The current state is in
> [the spec](../../specs/dockerization/SPEC.md); sections, texts and names cited here are those of the time of the work and may have changed since.
> What was suggested or deferred along the way is in the [backlog](../../specs/backlog/SPEC.md).

Spec: [`docs/specs/dockerization/SPEC.md`](../../specs/dockerization/SPEC.md), cited as "SPEC §N". It is the source of truth; if it is wrong or
silent, stop and report.

## How to execute

- One branch, `feat/dockerization`. Sessions run in order; one session = one commit.
- Follow CLAUDE.md. Docker files have no unit tests: their "red" is the named command failing before the change, with its output in the report.
- Gate before every commit: `uv run pre-commit run --all-files`, `uv run pytest -m unit`, `uv run pytest -m integration`; after a change under
  `frontend/` also `npm run check` and `npm run build` there.
- Sessions 2–7 need a running Docker Desktop. If `docker info` fails, stop and report.
- Compose reads the user's `.env`. Never open or print it, never run `docker compose config` without `--quiet`, and make no request that calls the LLM.
- Stop only containers of this project. Run `docker compose down -v` only on a volume this work created, never after the user has begun to use the application in it.
- Commit headers follow `commitlint.config.js` (types `ci`, `docs`, `feature`, `fix`, `refactor`, `revert`, `test`; a scope and a body are required).

Session report:
```
Session <N>: <title>
- Commit: <sha> <header>
- Files changed: <list>
- Tests or checks (seen red first: yes/no, with the failure reason): <list>
- Gates: pre-commit, unit (coverage %), integration, frontend: <ok/fail>
- Deviations from the plan or SPEC: <none | list>
- Open issues / blockers: <none | list>
```

## Sessions

Sessions 1–4 describe the work as it was done on 2026-12-29. Where they differ from session 5 or the SPEC, those two win.

### Session 1: Health endpoint
- Goal: SPEC §2.
- Files to touch: `src/llm_resume_screening/api/routes/health.py` (new), `api/schemas.py`, `api/app.py`,
  `tests/unit/llm_resume_screening/api/routes/health_test.py` (new), `frontend/src/api/schema.d.ts` (generated), `frontend/playwright.config.ts`,
  `docs/specs/resume-screening-prototype/backend.md` (section 10: a table row after `/config`; the module list if it names the routes),
  `docs/specs/resume-screening-prototype/core.md` (2.2: `health.py` in the routes).
- Test to write first (red: 404), with the fixtures `http` and `repo` as in `config_test.py`: `GET /api/health` → 200, body exactly
  `{"status": "ok"}`, `repo.mock_calls == []`.
- Acceptance: SPEC §9.1; `npm run e2e` passes with the new address; a second `npm run api:types` changes nothing.
- Out of scope: Docker files.
- Commit: `feature(api): add a health endpoint for service startup`
- [x] Done
- [x] Approved

### Session 2: Backend image
- Goal: SPEC §3, the `backend` service and the volume of §5, the backend workflow of §8.
- Files to touch: `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `.github/workflows/backend-docker-build.yaml` (all new),
  `docs/specs/resume-screening-prototype/testing.md` (13.1: a row for the workflow).
- Red first: `docker build -t backend .` fails because there is no Dockerfile.
- Checks:
  1. The steps of the workflow run locally in Git Bash and end healthy. Without the two keys the container never becomes healthy (the check can fail). Remove both containers.
  2. `docker compose config --quiet`; `docker compose up -d --build --wait backend` exits 0; `http://127.0.0.1:8000/api/health` answers.
  3. `docker compose exec backend id -u` is not 0; `/app` in the image holds only `.venv` and an empty `data` (SPEC §9.7).
  4. Create a session with `POST /api/sessions`, then `docker compose down` and `up` again: `GET /api/sessions/{id}` → 200 (SPEC §9.5).
- Out of scope: the frontend service, Makefile, README.
- Commit: `feature(docker): add the backend image and its compose service`
- [x] Done
- [x] Approved

### Session 3: Frontend image
- Goal: SPEC §4, the `frontend` service of §5, the frontend workflow of §8.
- Files to touch: `frontend/Dockerfile`, `frontend/.dockerignore`, `frontend/nginx.conf`, `.github/workflows/frontend-docker-build.yaml` (all new),
  `docker-compose.yml`, `docs/specs/resume-screening-prototype/testing.md` (13.1: a row for the workflow).
- Red first: `docker build -t frontend frontend` fails because there is no Dockerfile.
- Checks:
  1. `docker compose down`, then `docker compose up -d --build --wait` exits 0 (SPEC §9.2).
  2. With `curl`: SPEC §9.3 and §9.4. The two files are generated outside the repository (lines of ordinary words) and deleted afterwards.
  3. SPEC §9.6: `docker compose up -d --force-recreate --no-deps --wait backend`, then `/api/health` through nginx within 10 s. The new container
     may get the old address, so also check that `docker compose stop backend` gives 502 and a start brings 200 back.
  4. A syntax error put into `nginx.conf` makes the image build fail; undo it.
  5. The page opens in a browser without console errors.
- Out of scope: Makefile, README.
- Commit: `feature(docker): serve the frontend build with nginx`
- [x] Done
- [x] Approved

### Session 4: Commands, README, removal of the service script
- Goal: SPEC §6 and §7.
- Before the removal: `uv run python scripts/services.py status`. If a service runs, ask the user before stopping it.
- Files to touch: `Makefile`, `README.md`, `.env.example` (notes only), `pyproject.toml` and `uv.lock` (through `uv remove --dev psutil types-psutil`);
  deleted: `scripts/services.py`, `tests/unit/scripts/services_test.py`, `tests/unit/scripts/conftest.py`;
  in `docs/specs/resume-screening-prototype/`:
  - `core.md`: section 2 (how the services run, link to this spec), 2.1 (without `psutil`), 2.2 (without `services.py`, with the Docker files), 3.2 (the notes of the two variables).
  - `ui.md` section 12: keep the heading and the Makefile rows that do not concern services; replace the rest with a link to SPEC §5 and §6.
- Checks:
  1. `git grep -n -E "services\.py|psutil|data/run|make (start|stop|status)([^-]|$)"` finds only `docs/plans/` and `docs/specs/dockerization/`.
  2. `make`, `make build-backend`, `make start-frontend`, `make stop-frontend`, `make stop-backend` from PowerShell and Git Bash; `make start` is an unknown target.
     From a stopped state `make start-frontend` starts only the frontend: `/` answers 200 and `/api/health` 502; after `make start-backend` it answers 200.
  3. With the containers stopped, `make dev-backend` and `make dev-frontend` start, answer and leave no process after Ctrl+C.
  4. `tests/unit/scripts/export_openapi_test.py` and `tests/integration/settings_env_example_test.py` pass.
- Commit: `refactor(tooling): replace the service script with docker compose`
- [x] Done
- [x] Approved

### Session 5: Changes after the review
- Goal: bring the files to the current SPEC §3.1, §5, §6.1, §6.2 and §8. The frontend image (§4) does not change.
- Files to touch:
  - `Dockerfile`: install `curl` (its own `RUN` before `useradd`), remove `HEALTHCHECK`.
  - `docker-compose.yml`: a `healthcheck` for each service.
  - `.github/workflows/backend-docker-build.yaml`, `.github/workflows/frontend-docker-build.yaml`: the steps of SPEC §8, `timeout-minutes: 5`.
  - `Makefile`: remove `build-backend` and `build-frontend`, add `start` and `stop` (`.PHONY`, `help`, targets).
  - `README.md`, "Run with Docker": one table with and without `make`; first both services (`make start`, `make stop`), then one; no build rows.
  - `docs/specs/resume-screening-prototype/testing.md` (13.1): the frontend workflow's row also says that the page answers; the backend's row says that
    `/api/health` answers instead of "becomes healthy".
  - `docs/specs/resume-screening-prototype/ui.md` (section 12): the row `build-*`, `start-*`, … becomes `start`, `stop` for both services and
    `start-*`, `stop-*`, `dev-*` for one.
- Red first: `make -n start` is an unknown target; after `docker compose up -d --build --wait` the frontend container has no health status
  (`docker inspect -f "{{.State.Health}}"` gives `<nil>`).
- Checks:
  1. `docker compose config --quiet`; `make start` exits 0 and `docker compose ps` shows both services as healthy; `/api/health` through nginx answers 200.
  2. `make stop`, then `make start`: a session created before is still there (SPEC §9.5). Never `down -v`.
  3. From a stopped state `make start-frontend` starts only the frontend, and it becomes healthy.
  4. A hanging backend makes `up --wait` fail within 30 s (SPEC §9.9): use a temporary override file outside the repository with
     `command: sleep infinity` and another project name (`-p`), without published ports; remove that project afterwards.
  5. The steps of both workflows run locally in Git Bash and pass. The backend job started without the two keys fails at "Check health".
     Remove both containers. Port 8000 must be free, so stop the Compose services first.
  6. `make`, `make start` and `make stop` work from PowerShell and Git Bash; `make build-backend` is an unknown target.
  7. `git grep -n -E "HEALTHCHECK|build-(backend|frontend)"` finds only `docs/plans/` and `docs/specs/dockerization/`.
- Out of scope: `frontend/Dockerfile`, `frontend/nginx.conf`, Compose in CI, application code.
- Commit: `refactor(docker): move health checks to compose and simplify commands`
- [x] Done
- [x] Approved

### Session 6: End-to-end tests without Python
- Goal: `docs/specs/resume-screening-prototype/ui.md` §11.11. A prototype of it passed all three scenarios on Windows on 2026-12-30.
- Files to touch:
  - `frontend/e2e/fake-llm.ts`, `frontend/e2e/teardown.ts` (new); `frontend/e2e/fake_backend.py` (deleted).
  - `frontend/playwright.config.ts`: three servers and `globalTeardown`; `frontend/package.json`: `pree2e`.
  - `.github/workflows/e2e-playwright.yaml`: remove "Install uv" and "Install Python dependencies".
  - `pyproject.toml`: remove the ruff entry for `frontend/e2e/*`.
  - `README.md`: the end-to-end tests need Docker running.
- The scenarios (`*.spec.ts`), `test-data.ts`, the integration tests and the application code do not change.
- Red first: delete `fake_backend.py` and point the config at the new servers; `npm run e2e` fails because `e2e/fake-llm.ts` does not exist.
- Checks:
  1. `npm run e2e` passes; afterwards no container `resume-screening-e2e` exists and ports 8010, 8011 and 5183 are free.
  2. With a container of that name left running on port 8010, `npm run e2e` still passes.
  3. A test can fail: with the rating rule of the fake changed for a moment, `main-path.spec.ts` fails. Undo it.
  4. `make test-ui-e2e` works from PowerShell and Git Bash.
  5. `git grep -n -E "fake_backend|data/e2e"` finds only `docs/plans/`.
  6. `npm run check` and `npm run build`, pre-commit, unit and integration tests.
- The old `data/e2e/` is not tracked by git: ask the user before deleting it.
- Only CI can prove the way from the container to the host on Linux; check this job first in the pull request.
- Out of scope: `npm run api:types`, which still uses uv because it reads the backend's schema.
- Commit: `test(e2e): replace the python backend script with a fake llm provider`
- [x] Done
- [x] Approved

### Session 7: `openapi.json` as the contract
- Goal: `docs/specs/resume-screening-prototype/ui.md` §11.2, SPEC §4.1, §4.3 and §6.1 (`api-schema`).
- Test to write first, in `tests/unit/scripts/export_openapi_test.py`: `test_committed_schema_is_up_to_date` runs `export_openapi.main` into `tmp_path`
  and compares the text with `openapi.json` in the root (path from `__file__`); the assertion message says to run `make api-schema`. Red: there is no file.
- Files to touch, backend and repository:
  - `openapi.json` (new, generated).
  - `.pre-commit-config.yaml`: exclude `openapi.json` in `check-added-large-files`, as the lock files; a local hook after `mypy`:
    ```yaml
      - id: api-schema
        name: api schema
        entry: uv run python scripts/export_openapi.py openapi.json
        language: system
        files: ^src/llm_resume_screening/(api|domain)/.*\.py$
        pass_filenames: false
    ```
  - `Makefile`: `api-types` becomes `api-schema`. `.gitignore`: `frontend/openapi.json` becomes `frontend/src/api/schema.d.ts`.
  - `scripts/export_openapi.py`: no change. `README.md`: the row of `api-types` becomes `api-schema`.
  - `CLAUDE.md`, "Frontend": after an API change the hook updates `openapi.json`; `schema.d.ts` is generated by npm and not committed.
- Files to touch, frontend:
  - `package.json`: `api:types`, `predev`, `pretypecheck`, `prebuild`.
  - `src/api/schema.d.ts`: `git rm --cached`. `biome.json` and `frontend/.dockerignore`: remove `openapi.json`. `Dockerfile`: `RUN npx vite build`.
  - `.github/workflows/frontend-lint.yaml`: remove the job `frontend-api-types`.
- Checks:
  1. The new test fails when a field in `api/schemas.py` changes and passes after `make api-schema`. Undo it.
  2. In a temporary clone: a commit with such a change stops once and passes after `git add openapi.json`; a commit that does not touch `api/` or `domain/` skips the hook.
  3. With `schema.d.ts` deleted, `npm run typecheck`, `npm run build` and `npm run dev` each create it, with `uv` and `python` blocked in `PATH`.
  4. A removed field in `openapi.json` that the frontend uses makes `npm run typecheck` fail. Undo it.
  5. In a clone without `schema.d.ts`: `docker build frontend` passes, and so does `npm run test:unit`.
  6. `git grep -n -E "\buv\b|python" -- frontend .github/workflows/frontend-*.yaml .github/workflows/e2e-playwright.yaml` finds no use of them (lock file aside).
  7. `npm run check`, `npm run build`, `npm run e2e`, pre-commit, unit and integration tests.
- `frontend-api-types` may be a required check of `master`: look with `gh api`, and ask the user before removing it there, else the pull request can never be merged.
- Commit: `refactor(api): make a committed openapi.json the contract with the frontend`
- [x] Done
- [x] Approved

### Session 8: Faster and safer CI
- Goal: `docs/specs/resume-screening-prototype/testing.md` §13.1 "When they run", "Time limits", "Caches"; `ui.md` §11.11; SPEC §8.
- Files to touch, all in `.github/workflows/`:
  - `concurrency` before `jobs` in the eight workflows with the `pull_request` trigger; not in `backend-coverage-check.yaml` and `frontend-coverage-check.yaml`.
  - `timeout-minutes` after `runs-on` in all eleven jobs, with the values of the table.
  - The cache step in `commit-msg-checks.yaml`, before the step that runs the hook. `pre-commit-checks.yaml` had it too; it was removed after the measurement.
- Before the change, from the run of commit `140f617`: "Run all pre-commit checks" 14 s, "Check commit messages" 10 s.
- Checks:
  1. `actionlint` (its Docker image) reports nothing for the workflows.
  2. Push. All eleven required checks are green, the coverage jobs among them.
  3. Run `pre-commit-checks` and `commit-msg-checks` again (`gh run rerun`): the cache is restored. Compare the whole jobs, not only the hook step, because
     restoring takes time too. If neither job gets faster, remove the cache step and its text in the spec, and say so.
  4. Cancelling: the push of the "Done" mark comes while the runs of an earlier push still go; those end as `cancelled`, the new ones are green.
- Out of scope: runs on `master`, path filters, Docker layer caches, the speed of Vitest.
- Commit: `ci(workflows): cancel old runs, limit every job and cache the hooks`
- [x] Done
- [x] Approved

## Pull request

1. All gates and `npm run e2e` locally, then push and open the PR from `.github/pull_request_template.md`. Say in it that the tests of the removed script went with it.
2. `gh pr checks <number> --watch` until green. The new workflows run on GitHub for the first time here.
3. Done on 2026-12-30: `backend-docker-build` and `frontend-docker-build` are required checks of `master`, `frontend-api-types` is not any more.
