"""Write the OpenAPI document of the backend; see docs/specs/resume-screening-prototype/ui.md section 11.2."""

import json
import sys
from collections.abc import Sequence
from pathlib import Path

from llm_resume_screening.api.app import create_app
from llm_resume_screening.config import Settings


def main(argv: Sequence[str]) -> None:
    settings = Settings(_env_file=None, extraction_llm_api_key="unused", evaluation_llm_api_key="unused")
    document = create_app(settings).openapi()
    Path(argv[0]).write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1:])
