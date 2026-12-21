# llm-resume-screening

LLM-assisted resume screening: ranks candidates against a vacancy, with a verbatim quote as evidence for every rating

## Setup
```
uv sync
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
```

Optional, for the tokensave code index (local dev tooling only; `.claude/settings.local.json` and `.mcp.json` are gitignored):
```
tokensave init
tokensave install --local --agent claude
uv run pre-commit install -c .tokensave-hooks.yaml --hook-type post-commit --hook-type post-merge --hook-type post-rewrite --hook-type post-checkout
```

## Tests
```
uv run pytest -m unit
uv run pytest -m integration
```
