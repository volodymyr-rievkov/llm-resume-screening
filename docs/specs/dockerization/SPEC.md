# SPEC: Dockerization

Each service has its own image, Docker Compose runs both, and the backend has a health endpoint. The files themselves are the
source of the exact values; this spec holds the reasons behind them. Code comments cite the section numbers: keep them stable.

## 1. Goal and scope

- `GET /api/health`, used by Compose, CI and Playwright.
- `Dockerfile` (backend), `frontend/Dockerfile` (static build served by nginx), `docker-compose.yml`.
- Makefile targets, two CI workflows.
- The end-to-end tests run against the backend's image: the prototype's [`ui.md`](../resume-screening-prototype/ui.md) 11.11.

Compose is a local tool. Images are not published, and there is no deployment, TLS or authentication
([backlog](../backlog/SPEC.md)).

| Decision | Reason |
|---|---|
| nginx serves the frontend in the container | the build is static files; Vite's servers are not meant for production |
| nginx sets no body limit | `MAX_FILE_BYTES` in the backend stays the only limit |
| Health does not query the database or the LLM | the server answers only after the lifespan has opened the database; a check must not cost provider calls |
| Health checks are in `docker-compose.yml`, not in a Dockerfile | a Dockerfile only describes the build |
| The checks use `curl`, which is installed in the backend image | readable; costs 19 MB |
| `make start` and `make stop` act on both services, `start-*` and `stop-*` on one; no `build-*` | starting already builds |
| CI has one workflow per image; each builds, starts and checks its own image, without Compose | a failure names its part |
| End-to-end tests replace the LLM provider (a Node server), not the backend | the frontend's tests need no Python; the real image and the real provider client are tested too |
| `openapi.json` is in the root and committed; the backend writes it, the frontend reads it | neither part writes into the other's folder or needs its tools |
| A pre-commit hook updates `openapi.json`; `schema.d.ts` is not in git, npm scripts generate it | no step to remember, no second generated file in git |
| The frontend image is built without a type check | its build context has no `openapi.json`, and types are dropped in a build anyway; CI checks them |

## 2. Health endpoint

`GET /api/health` (`api/routes/health.py`, `HealthOut` in `api/schemas.py`) answers 200 `{"status": "ok"}` and has no
dependencies. It has no error answer of its own: before the lifespan is ready the port does not accept connections.

## 3. Backend image

`Dockerfile` in the repository root, two stages: `uv` installs the locked dependencies and the package into `.venv`, the second
stage takes only that environment.

- `README.md` is copied because `pyproject.toml` names it as the package's readme and the build fails without it.
- `curl` is there for the health check of Compose (section 5); the slim image has none. There is no `HEALTHCHECK` here.
- One uvicorn process, never `--workers`: session locks, running extractions and the evaluation runner live in its memory.
- The process runs as the user `app`. A named volume mounted on `/app/data` takes over that directory's owner, so `app` can
  write to it.
- No setting and no key is in the image. `.dockerignore` is an allowlist, so `.env`, `data/` and anything added later stay out.

## 4. Frontend image

### 4.1 `frontend/Dockerfile`

Two stages: Node builds the page, nginx serves it.

- `npx vite build` and not `npm run build`: that one also checks types and needs `../openapi.json`, which is outside the build
  context.
- `nginx -t` makes the build fail on a broken configuration.
- The nginx image already has `curl` for the health check of Compose (section 5).

### 4.2 `frontend/nginx.conf`

- `client_max_body_size 0`: no limit here; the backend answers `file_too_large`.
- `resolver` (Docker's DNS) with a variable: the address is looked up while running. A fixed name is resolved only once, so a
  recreated backend with a new address would give 502 until nginx restarts. The path is passed on unchanged because `proxy_pass`
  has no URI.
- `proxy_read_timeout 600s`: one extraction may take 3 attempts × (3 calls × 15 s + 2 waits × 5 s) = 165 s with the default
  settings; nginx's default of 60 s would cut it.
- `try_files` answers links such as `/s/{id}/requirements` with the page.
- `no-cache` makes the browser revalidate, so a rebuilt page never refers to old file names.

## 5. `docker-compose.yml`

- Health checks run inside the container. `depends_on` and `--wait` use them. The frontend checks only its own page, so it is
  healthy without a backend.
- Their values were measured on 2026-12-30 (Docker Desktop, engine 28.4):

  | Value | Reason |
  |---|---|
  | `start_interval: 500ms` | the backend answers 3.2–3.6 s after its start, the frontend after about 1 s |
  | `start_period: 10s` | with half a CPU core the backend needs 6.0–6.3 s |
  | `timeout: 2s` | one check takes 0.10–0.14 s |
  | `interval: 5s`, `retries: 3` | one failed check does not make a service unhealthy; a real failure was reported after 13.9 s |

- `.env` is required; without it Compose stops with an error that names the file. It gives the backend its settings when the
  container starts, and Compose reads `FRONTEND_PORT` from it.
- `DATABASE_PATH` is fixed, so a local path in `.env` cannot move the database out of the volume.
- A named volume and not a folder of the host: SQLite runs in WAL mode, which is unreliable on a mounted Windows folder.
  `docker compose down` keeps the volume, `docker compose down -v` deletes all sessions.
- Ports are open on `127.0.0.1` only, because the application has no authentication. The backend's port is for `/docs`.
- `BACKEND_URL` is used only by the Vite server (local development); containers ignore it.
- **`docker compose config` prints the keys from `.env`.** Only `docker compose config --quiet` may be used.

## 6. Commands

### 6.1 Makefile

Every line works in `cmd` and in `sh`. The other targets: the prototype's `ui.md` section 12.

| Target | Runs |
|---|---|
| `start` | `docker compose up -d --build --wait` |
| `stop` | `docker compose down` (the data stays) |
| `start-backend` | `docker compose up -d --build --wait backend` |
| `stop-backend` | `docker compose stop backend` |
| `start-frontend` | `docker compose up -d --build --wait --no-deps frontend` |
| `stop-frontend` | `docker compose stop frontend` |
| `dev-backend` | uvicorn with `--reload` on port 8000, without Docker |
| `dev-frontend` | `npm --prefix frontend run dev` |

Each `start-*` and `stop-*` target acts on its own service only: `--no-deps` keeps `start-frontend` from starting the backend.
Without a backend the page opens and `/api` answers 502 until one runs; the frontend needs no restart then (4.2).

### 6.2 Running

- Docker Engine 25 or newer.
- Local development uses the same ports as the containers, so only one of the two can run.
- After a change of the database schema: `docker compose down -v` for containers, delete `data/app.db` for local development.
  Both delete all sessions.

## 8. CI

`backend-docker-build.yaml` and `frontend-docker-build.yaml`: build the image, start it (the backend with dummy keys), check that
`/api/health` or the page answers, on failure show the logs. No image is pushed.

The server needs a moment to start, so `curl` repeats the request. `--retry-all-errors` is needed because Docker accepts the
connection before the server listens. `--retry-max-time` limits the retries when each attempt times out.

CI does not check `docker-compose.yml` or the proxy of nginx: after a change there, check section 9 by hand.

## 9. Acceptance criteria

1. `GET /api/health` answers 200 `{"status": "ok"}`.
2. From a clean state `docker compose up -d --build --wait` exits 0 and both services are `healthy`.
3. Through `http://127.0.0.1:5173`: `/` and `/s/any/requirements` answer 200 with the page; `/api/health` answers as in 1.
4. `POST /api/files/text` through nginx: a 2 MB TXT file gives 200, a 6 MB one 413 with the code `file_too_large` (JSON of the
   backend, not a page of nginx).
5. A session created through the API is still there after `docker compose down` and `up`.
6. After the backend container is recreated, `/api/health` through nginx works again without restarting the frontend.
7. The backend process does not run as root; neither `.env` nor `data/` is in an image.
8. The Makefile targets work from PowerShell and Git Bash.
9. No Dockerfile has a `HEALTHCHECK`. `up --wait` fails within 30 s when the backend process hangs.
10. `npm run e2e` passes without Python and uv, and leaves no container behind; after a killed run the next one passes.
11. After a change of the API one repeated commit is enough to update `openapi.json`; no frontend script and no frontend workflow
    uses Python or uv.
