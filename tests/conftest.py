from pathlib import Path

import pytest

TESTS_ROOT = Path(__file__).parent


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        parts = item.path.relative_to(TESTS_ROOT).parts
        if parts[0] in {"unit", "integration"}:
            item.add_marker(getattr(pytest.mark, parts[0]))
