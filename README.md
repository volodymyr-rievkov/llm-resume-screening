# LLM-Assisted Resume Screening

A web application that helps a recruiter compare candidates with a vacancy. A language model reads the texts and judges the evidence; the scores are
calculated by code, and the decision stays with the recruiter.

1. **Vacancy:** paste the text or upload a file. The model extracts the requirements.
2. **Requirements:** edit them and drag them between Critical, Must have and Nice to have.
3. **Resumes:** upload DOCX, MD, PDF or TXT files.
4. **Results:** a ranked list with a score for each candidate. Every requirement that is met has a quote from the resume, and the code checks that the quote
   is really there. Download the results as CSV.

**Stack:** Python, FastAPI and SQLite; React, TypeScript and Vite; any OpenAI-compatible LLM provider (Groq by default).

> **Use test data only.** Resume texts are sent to the LLM provider as they are: personal details are not hidden.

## Requirements

- To run the application: [Docker](https://docs.docker.com/get-started/get-docker/) with Compose (Docker Engine 25 or newer)
- To develop and test it: [uv](https://docs.astral.sh/uv/) (it installs Python itself) and [Node.js](https://nodejs.org/) 24 or newer
- `make`, optional: every command below is also given without it

Run all commands in the root of the repository.

## Settings

Copy `.env.example` to `.env` and set the two provider keys (they may be the same):

```
EXTRACTION_LLM_API_KEY=...
EVALUATION_LLM_API_KEY=...
```

## Run with Docker

```
docker compose up -d --build --wait
```

This builds and starts both services: the frontend waits until the backend is healthy. Open <http://127.0.0.1:5173>. The backend is on
<http://127.0.0.1:8000>, its API documentation on <http://127.0.0.1:8000/docs>.

| Action | Command |
|---|---|
| Stop both (the data stays) | `docker compose down` |
| What is running | `docker compose ps` |
| Logs | `docker compose logs -f backend` (or `frontend`) |

One service at a time:

| Action | With make | Without make |
|---|---|---|
| Build the backend image | `make build-backend` | `docker compose build backend` |
| Build and start the backend | `make start-backend` | `docker compose up -d --build --wait backend` |
| Stop the backend | `make stop-backend` | `docker compose stop backend` |
| Build the frontend image | `make build-frontend` | `docker compose build frontend` |
| Build and start the frontend | `make start-frontend` | `docker compose up -d --build --wait --no-deps frontend` |
| Stop the frontend | `make stop-frontend` | `docker compose stop frontend` |

- The frontend can run alone, but needs the backend to do anything.
- The sessions are in a Docker volume. `docker compose down -v` deletes them all; do this after an update that changes the database schema.
- Another port for the frontend: `FRONTEND_PORT` in `.env`.
- `docker compose config` prints the provider keys; use `docker compose config --quiet` to check the file.

## Local development

Install the dependencies, the git hooks and the browser for the end-to-end tests:

| With make | Without make |
|---|---|
| `make install` | `uv sync`<br>`uv run pre-commit install --hook-type pre-commit --hook-type commit-msg`<br>`npm --prefix frontend ci`<br>`npm --prefix frontend run e2e:install` |

On Linux the browser may also need system packages: `npx playwright install-deps chromium` in `frontend/`.

Run each service in its own terminal. Both reload after a change of the code; Ctrl+C stops them (on Windows npm
may ask "Terminate batch job": answer Y).

| Service | With make | Without make |
|---|---|---|
| Backend | `make dev-backend` | `uv run uvicorn llm_resume_screening.api.app:create_app --factory --reload --reload-dir src --port 8000` |
| Frontend | `make dev-frontend` | `npm --prefix frontend run dev` |

- The addresses are the same as with Docker, so stop the containers first.
- Other addresses: `BACKEND_URL` (used only here) and `FRONTEND_PORT` in `.env`. The backend needs the same port in `--port`.
- The sessions are in `data/app.db`, apart from those in Docker. After an update that changes the database schema, stop the backend and
  delete this file. This deletes all local sessions.

## Tests and checks

No test calls the LLM provider or needs the keys.

| What | With make | Without make |
|---|---|---|
| Backend unit tests | `make test-unit` | `uv run pytest -m unit` |
| … with coverage | `make test-unit-cov` | `uv run pytest -m unit --cov` |
| Backend integration tests | `make test-integration` | `uv run pytest -m integration` |
| … with coverage | `make test-integration-cov` | `uv run pytest -m integration --cov` |
| Frontend unit tests | `make test-ui` | `npm --prefix frontend run test:unit` |
| … with coverage | `make test-ui-cov` | `npm --prefix frontend run test` |
| End-to-end tests | `make test-ui-e2e` | `npm --prefix frontend run e2e` |
| All pre-commit checks | `make pre-commit` | `uv run pre-commit run --all-files` |
| Frontend lint and types | `make lint-ui` | `npm --prefix frontend run lint`<br>`npm --prefix frontend run typecheck` |
| Regenerate the API types | `make api-types` | `npm --prefix frontend run api:types` |

`make` without a target lists all commands.

## Code index for AI tools (optional)

Local dev tooling only, not needed to run or test the application (`.claude/settings.local.json` and `.mcp.json` are gitignored):
```
tokensave init
tokensave install --local --agent claude
uv run pre-commit install -c .tokensave-hooks.yaml --hook-type post-commit --hook-type post-merge --hook-type post-rewrite --hook-type post-checkout
```
