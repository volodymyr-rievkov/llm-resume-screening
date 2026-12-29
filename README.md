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

- [uv](https://docs.astral.sh/uv/) (it installs Python itself)
- [Node.js](https://nodejs.org/) 24 or newer
- `make`, optional: every command below is also given without it

## Installation

Run all commands in the root of the repository.

| With make | Without make |
|---|---|
| `make install` | `uv sync`<br>`uv run pre-commit install --hook-type pre-commit --hook-type commit-msg`<br>`npm --prefix frontend ci`<br>`npm --prefix frontend run e2e:install` |

The last command downloads the browser for the end-to-end tests. On Linux it may also need system packages: `npx playwright install-deps chromium` in `frontend/`.

Then copy `.env.example` to `.env` and set the two provider keys (they may be the same):

```
EXTRACTION_LLM_API_KEY=...
EVALUATION_LLM_API_KEY=...
```

## Start and stop

| Action | With make (in the background) | Without make (in the foreground) |
|---|---|---|
| Start the backend | `make start-backend` | `uv run uvicorn llm_resume_screening.api.app:create_app --factory --port 8000` |
| Stop the backend | `make stop-backend` | Ctrl+C |
| Start the frontend | `make start-frontend` | `npm --prefix frontend run dev` |
| Stop the frontend | `make stop-frontend` | Ctrl+C |
| Both at once | `make start`, `make stop` | two terminals |
| What is running | `make status` | – |

Open <http://127.0.0.1:5173>. The backend is on <http://127.0.0.1:8000>, its API documentation on <http://127.0.0.1:8000/docs>.

- To run in the background without make: `uv run python scripts/services.py start` (also `stop` and `status`, with `backend` or `frontend` for only one).
- The logs of the background services are in `data/run/`.
- Other addresses: `BACKEND_URL` and `FRONTEND_PORT` in `.env`. Started by hand, the backend needs the same port in `--port`.
- After an update that changes the database schema, stop the backend and delete `data/app.db`. This deletes all sessions.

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
