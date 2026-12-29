"""The real app with a rule-based fake LLM; see specs/resume-screening-prototype/ui.md section 11.11."""

import asyncio
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import uvicorn

from llm_resume_screening.api.app import create_app
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Category
from llm_resume_screening.llm.client import LlmRequest

DATABASE = Path(__file__).parents[2] / "data" / "e2e" / "app.db"
SLOW_MARKER = "[slow]"
SLOW_SECONDS = 2
PREFIXES = {"Critical: ": Category.CRITICAL, "Must have: ": Category.MUST_HAVE, "Nice to have: ": Category.NICE_TO_HAVE}


def _between(start: str, end: str, text: str) -> str:
    return text.split(start, 1)[1].rsplit(end, 1)[0]


def _extract(vacancy: str) -> dict[str, list[dict[str, str]]]:
    found: dict[str, list[dict[str, str]]] = {category.value: [] for category in Category}
    for line in vacancy.splitlines():
        for prefix, category in PREFIXES.items():
            if line.startswith(prefix):
                found[category.value].append({"quote": line, "text": line.removeprefix(prefix)})
    return found


def _rate(requirement: dict[str, str], resume: str) -> dict[str, Any]:
    quote = next((line for line in resume.splitlines() if requirement["text"] in line), None)
    return {
        "requirement_id": requirement["id"],
        "quote": quote,
        "explanation": "Stated directly." if quote else "Not mentioned.",
        "rating": 2 if quote else 0,
    }


class RuleBasedLlm:
    model = "fake-e2e-model"

    async def complete_json(self, request: LlmRequest) -> str:
        if "ratings" in request.schema["properties"]:
            requirements = json.loads(re.search(r"Requirements:\n(.+)", request.user)[1])  # type: ignore[index]
            resume = _between("<resume>\n", "\n</resume>", request.user)
            return json.dumps({"ratings": [_rate(requirement, resume) for requirement in requirements]})
        vacancy = _between("<vacancy>\n", "\n</vacancy>", request.user)
        if SLOW_MARKER in vacancy:
            await asyncio.sleep(SLOW_SECONDS)
        return json.dumps(_extract(vacancy))


def main(argv: Sequence[str]) -> None:
    for path in DATABASE.parent.glob(f"{DATABASE.name}*"):
        path.unlink()
    settings = Settings(
        _env_file=None,
        extraction_llm_api_key="unused",
        evaluation_llm_api_key="unused",
        database_path=DATABASE,
    )
    llm = RuleBasedLlm()
    uvicorn.run(create_app(settings, llm, llm), host="127.0.0.1", port=int(argv[0]), log_level="warning")


if __name__ == "__main__":
    main(sys.argv[1:])
