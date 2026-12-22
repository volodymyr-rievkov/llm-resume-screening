from pathlib import Path

import pytest

from llm_resume_screening.llm.rate_limit import Sleep

TESTS_ROOT = Path(__file__).parent


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        parts = item.path.relative_to(TESTS_ROOT).parts
        if parts[0] in {"unit", "integration"}:
            item.add_marker(getattr(pytest.mark, parts[0]))


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def sleep(sleeps: list[float]) -> Sleep:
    async def record(seconds: float) -> None:
        sleeps.append(seconds)

    return record
