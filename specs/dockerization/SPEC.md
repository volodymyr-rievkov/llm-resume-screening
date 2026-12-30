# SPEC: Dockerization

Each service gets its own image, Docker Compose runs both, and the backend gets a health endpoint. This replaces the service script and
section 12 of the prototype's [`ui.md`](../resume-screening-prototype/ui.md). Texts in code blocks are exact.

## 1. Goal and scope

In scope:
1. `GET /api/health`, used by Compose, CI and Playwright.
2. `Dockerfile` (backend), `frontend/Dockerfile` (static build served by nginx), `docker-compose.yml`.
3. Removal of `scripts/services.py` and of `make status`; `make start` and `make stop` now run Docker Compose.
4. New Makefile targets, README, two CI workflows.
5. End-to-end tests against the backend's image instead of a Python script: the prototype's [`ui.md`](../resume-screening-prototype/ui.md) 11.11.
6. A committed `openapi.json` as the only link between backend and frontend: `ui.md` 11.2.

Out of scope: publishing images, deployment, TLS, authentication, hot reload in containers, end-to-end tests against the frontend's container, Compose in CI.

Decisions agreed with the user on 2026-12-29 and, after the review, on 2026-12-30:

| Decision | Reason |
|---|---|
| nginx serves the frontend in the container | the build is static files; Vite's servers are not meant for production |
| nginx sets no body limit | `MAX_FILE_BYTES` in the backend stays the only limit |
| Health does not query the database or the LLM | the server answers only after the lifespan has opened the database; a check must not cost provider calls |
| Health checks are in `docker-compose.yml`, not in a Dockerfile | a Dockerfile only describes the build |
| The checks use `curl`, which is installed in the backend image | readable; costs 19 MB (298 → 317 MB) |
| `make start` and `make stop` act on both services, `start-*` and `stop-*` on one; no `build-*` | starting already builds |
| CI has one workflow per image; each builds, starts and checks its own image, without Compose | Compose is a local tool |
| End-to-end tests replace the LLM provider (a Node server), not the backend | the frontend's tests need no Python; the real image and the real provider client are tested too |
| `openapi.json` is in the root and committed; the backend writes it, the frontend reads it | neither part writes into the other's folder or needs its tools |
| A pre-commit hook updates `openapi.json`; `schema.d.ts` is not in git, npm scripts generate it | no step to remember, no second generated file in git |
| The frontend image is built without a type check | its build context has no `openapi.json`, and types are dropped in a build anyway; CI checks them |
| Integration tests keep `FakeLlmClient` | same process and language; each test scripts its answers |

## 2. Health endpoint

- `src/llm_resume_screening/api/routes/health.py`: `router = APIRouter(prefix="/health")`; `@router.get("")`
  `async def get_health() -> HealthOut` returns `HealthOut(status="ok")`. No dependencies.
- `api/schemas.py`: `class HealthOut(BaseModel)` with `status: Literal["ok"]`.
- `api/app.py`: `health` joins the modules that are included with `API_PREFIX`.
- Response: 200 `{"status": "ok"}`. No error answer of its own: before the lifespan is ready the port does not accept connections.
- The OpenAPI schema changes, so `openapi.json` is regenerated (`ui.md` 11.2).
- `frontend/playwright.config.ts`: the backend's `webServer.url` becomes `${BACKEND_URL}/api/health`.

## 3. Backend image

### 3.1 `Dockerfile` (repository root)

```dockerfile
# See specs/dockerization/SPEC.md section 3.
FROM python:3.13-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/
ENV UV_PYTHON_DOWNLOADS=0 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_NO_DEV=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-project
COPY README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-editable

FROM python:3.13-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
RUN useradd --system app && install -d -o app data
COPY --from=builder /app/.venv ./.venv
ENV PATH="/app/.venv/bin:$PATH"
USER app
EXPOSE 8000
CMD ["uvicorn", "llm_resume_screening.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
```

- `README.md` is copied because `pyproject.toml` names it as the package's readme and the build fails without it.
- `curl` is there for the health check of Compose (section 5); the slim image has none. There is no `HEALTHCHECK` here.
- One uvicorn process, never `--workers`: session locks, running extractions and the evaluation runner live in its memory.
- No setting and no key is in the image. A named volume mounted on `/app/data` takes over that directory's owner, so `app` can write to it.

### 3.2 `.dockerignore` (repository root)

An allowlist, so `.env`, `data/` and anything added later stay out:

```
*
!pyproject.toml
!uv.lock
!README.md
!src
**/__pycache__
```

## 4. Frontend image

### 4.1 `frontend/Dockerfile`

```dockerfile
# See specs/dockerization/SPEC.md section 4.
FROM node:24-slim AS builder
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npx vite build

FROM nginx:1.30-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html
RUN nginx -t
EXPOSE 80
```

`npx vite build` and not `npm run build`: that one also checks types and needs `../openapi.json`, which is outside the build context.
`nginx -t` makes the build fail on a broken configuration. The image's own command starts nginx. The nginx image already has `curl` for the health check of Compose (section 5).

### 4.2 `frontend/nginx.conf`

```nginx
# See specs/dockerization/SPEC.md section 4.2.
server {
    listen 80;
    root /usr/share/nginx/html;
    client_max_body_size 0;

    location /api/ {
        resolver 127.0.0.11 valid=5s;
        set $backend http://backend:8000;
        proxy_pass $backend;
        proxy_set_header Host $http_host;
        proxy_read_timeout 600s;
    }

    location / {
        try_files $uri /index.html;
        add_header Cache-Control no-cache;
    }
}
```

- `client_max_body_size 0`: no limit here; the backend answers `file_too_large`.
- `resolver` (Docker's DNS) with a variable: the address is looked up while running. A fixed name is resolved only once, so a recreated
  backend with a new address would give 502 until nginx restarts. The path is passed on unchanged because `proxy_pass` has no URI.
- `proxy_read_timeout`: one extraction may take 3 attempts × (3 calls × 30 s + 2 waits × 5 s) = 300 s with the default settings; the default of 60 s would cut it.
- `try_files` answers links such as `/s/{id}/requirements` with the page.
- `no-cache` makes the browser revalidate, so a rebuilt page never refers to old file names.

### 4.3 `frontend/.dockerignore`

```
node_modules
dist
coverage
playwright-report
test-results
blob-report
```

## 5. `docker-compose.yml` (repository root)

```yaml
# See specs/dockerization/SPEC.md section 5.
name: llm-resume-screening

services:
  backend:
    build: .
    env_file: .env
    environment:
      DATABASE_PATH: data/app.db
    ports:
      - "127.0.0.1:8000:8000"
    volumes:
      - backend-data:/app/data
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8000/api/health"]
      interval: 5s
      timeout: 2s
      retries: 3
      start_period: 10s
      start_interval: 500ms

  frontend:
    build: ./frontend
    depends_on:
      backend:
        condition: service_healthy
    ports:
      - "127.0.0.1:${FRONTEND_PORT:-5173}:80"
    healthcheck:
      test: ["CMD", "curl", "-fsS", "-o", "/dev/null", "http://127.0.0.1/"]
      interval: 5s
      timeout: 2s
      retries: 3
      start_period: 10s
      start_interval: 500ms

volumes:
  backend-data:
```

- Health checks run inside the container; exit code 0 means healthy. `depends_on` and `--wait` use them. The frontend checks only its own page,
  so it is healthy without a backend.
- Their values were measured on 2026-12-30 (Docker Desktop, engine 28.4):

  | Value | Reason |
  |---|---|
  | `start_interval: 500ms` | the backend answers 3.2–3.6 s after its start, the frontend after about 1 s |
  | `start_period: 10s` | with half a CPU core the backend needs 6.0–6.3 s |
  | `timeout: 2s` | one check takes 0.10–0.14 s |
  | `interval: 5s`, `retries: 3` | one failed check does not make a service unhealthy; a real failure was reported after 13.9 s |

  `up --wait` took 5.1 s when all is well, and failed after 2.6 s for a process that exits and 21.8 s for one that hangs.
- `.env` is required; without it Compose stops with an error that names the file. It gives the backend its settings when the container
  starts, and Compose reads `FRONTEND_PORT` from it.
- `DATABASE_PATH` is fixed, so a local path in `.env` cannot move the database out of the volume.
- A named volume and not a folder of the host: SQLite runs in WAL mode, which is unreliable on a mounted Windows folder.
  An existing `data/app.db` is not carried over. `docker compose down` keeps the volume, `docker compose down -v` deletes all sessions.
- Ports are open on `127.0.0.1` only, because the application has no authentication. The backend's port is for `/docs`.
- `BACKEND_URL` is used only by the Vite server (local development); containers ignore it.
- **`docker compose config` prints the keys from `.env`.** Only `docker compose config --quiet` may be used.

## 6. Commands

### 6.1 Makefile

`SERVICES`, `status` and `api-types` are removed. `start`, `stop` and the targets for one service run Docker Compose, the `dev-*` targets and `api-schema` are new; all others stay. Every line
still works in `cmd` and in `sh`. `.PHONY` and `help` list the new set.

| Target | Runs | Help text |
|---|---|---|
| `start` | `docker compose up -d --build --wait` | build and start both containers |
| `stop` | `docker compose down` | stop both containers, the data stays |
| `start-backend` | `docker compose up -d --build --wait backend` | build and start the backend container |
| `stop-backend` | `docker compose stop backend` | stop the backend container |
| `start-frontend` | `docker compose up -d --build --wait --no-deps frontend` | build and start the frontend container |
| `stop-frontend` | `docker compose stop frontend` | stop the frontend container |
| `dev-backend` | `uv run uvicorn llm_resume_screening.api.app:create_app --factory --reload --reload-dir src --port 8000` | run the backend locally with reload |
| `dev-frontend` | `npm --prefix frontend run dev` | run the frontend locally with reload |
| `api-schema` | `uv run python scripts/export_openapi.py openapi.json` | regenerate the API schema |

Each `start-*` and `stop-*` target acts on its own service only: `--no-deps` keeps `start-frontend` from starting the backend. Without a backend the page opens and
`/api` answers 502 until one runs; the frontend needs no restart then (4.2).

### 6.2 README

- **Requirements:** Docker with Compose (Docker Engine 25 or newer) to run the application; uv, Node.js and `make` for development; the end-to-end tests also need Docker.
- **Order:** copy `.env.example` to `.env` and set the keys; run with Docker; local development; tests and checks.
- **Run with Docker:** a table of the commands for both services and for one, with and without `make`, `docker compose ps`,
  `docker compose logs -f backend`, the addresses, where the data is and how to delete it (6.1, 5).
- **Local development:** `make install` and its plain commands, the two `dev-*` targets with their plain commands, stop with Ctrl+C. It uses the
  same ports as the containers, so only one of the two can run. `BACKEND_URL` applies only here; `FRONTEND_PORT` to both.
- After a change of the database schema: `docker compose down -v` for containers, delete `data/app.db` for local development. Both delete all sessions.
- Every mention of `scripts/services.py`, `make status` and `data/run/` goes.

### 6.3 `.env.example`

Only the notes of the two frontend variables change; names and values stay:
- `BACKEND_URL`: `# local development only: backend the Vite server passes /api on to`
- `FRONTEND_PORT`: `# port of the frontend on 127.0.0.1, local and in Docker`

## 7. Removed

- `scripts/services.py`, `tests/unit/scripts/services_test.py`, `tests/unit/scripts/conftest.py` (its fixtures serve only that test).
  The tests go because their subject goes. The defaults of the two addresses stay covered by `frontend/dev-server.test.ts`.
- Dev dependencies `psutil` and `types-psutil` (`uv remove --dev`).

`scripts/export_openapi.py` and its test stay.

## 8. CI

Two workflows on pull requests to `master`, with `permissions: contents: read`, `timeout-minutes: 5`, the `is_template` condition of the
others and `actions/checkout@v4`. No image is pushed.

| Workflow and job | Steps |
|---|---|
| `backend-docker-build.yaml`, `backend-docker-build` | build, start with dummy keys, check health, on failure show the logs |
| `frontend-docker-build.yaml`, `frontend-docker-build` | build, start, check that the page answers, on failure show the logs |

Steps of the backend job after the checkout:

```yaml
      - name: Build the image
        run: docker build -t backend .

      - name: Start the container
        run: docker run -d --name backend -p 8000:8000 -e EXTRACTION_LLM_API_KEY=unused -e EVALUATION_LLM_API_KEY=unused backend

      - name: Check health
        run: curl --fail --silent --show-error --retry 20 --retry-delay 1 --retry-max-time 20 --retry-all-errors --max-time 2 http://127.0.0.1:8000/api/health

      - name: Show the logs
        if: failure()
        run: docker logs backend
```

Steps of the frontend job after the checkout:

```yaml
      - name: Build the image
        run: docker build -t frontend frontend

      - name: Start the container
        run: docker run -d --name frontend -p 8080:80 frontend

      - name: Check health
        run: curl --fail --silent --show-error --retry 20 --retry-delay 1 --retry-max-time 20 --retry-all-errors --max-time 2 --output /dev/null http://127.0.0.1:8080/

      - name: Show the logs
        if: failure()
        run: docker logs frontend
```

The server needs a moment to start, so `curl` repeats the request. `--retry-all-errors` is needed because Docker accepts the connection before
the server listens. `--retry-max-time 20` limits the retries when each attempt times out. Measured locally: the backend passes after 4.4 s, the
frontend after 1.4 s, a broken backend fails after about 22 s.

CI does not check `docker-compose.yml` or the proxy of nginx. Section 9 does, once, by hand.

## 9. Acceptance criteria

1. `GET /api/health` answers 200 `{"status": "ok"}`.
2. From a clean state `docker compose up -d --build --wait` exits 0 and both services are `healthy`.
3. Through `http://127.0.0.1:5173`: `/` and `/s/any/requirements` answer 200 with the page; `/api/health` answers as in 1.
4. `POST /api/files/text` through nginx: a 2 MB TXT file gives 200, a 6 MB one 413 with the code `file_too_large` (JSON of the backend, not a page of nginx).
5. A session created through the API is still there after `docker compose down` and `up`.
6. After the backend container is recreated, `/api/health` through nginx works again without restarting the frontend.
7. The backend process does not run as root; neither `.env` nor `data/` is in an image.
8. The Makefile targets work from PowerShell and Git Bash; nothing refers to the removed script, except the history in the prototype's plans.
9. No Dockerfile has a `HEALTHCHECK`. `up --wait` fails within 30 s when the backend process hangs.
10. `npm run e2e` passes without Python and uv, and leaves no container behind; after a killed run the next one passes.
11. After a change of the API one repeated commit is enough to update `openapi.json`; no frontend script and no frontend workflow uses Python or uv.
12. All local gates and all checks of the pull request are green.
