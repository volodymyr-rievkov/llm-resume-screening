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
RUN useradd --system app && install -d -o app data
COPY --from=builder /app/.venv ./.venv
ENV PATH="/app/.venv/bin:$PATH"
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --retries=3 --start-period=30s --start-interval=1s \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/health', timeout=2)"]
CMD ["uvicorn", "llm_resume_screening.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
