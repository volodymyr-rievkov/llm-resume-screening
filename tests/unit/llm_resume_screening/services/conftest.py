import pytest


@pytest.fixture
def sleeps():
    return []


@pytest.fixture
def sleep(sleeps):
    async def record(seconds: float) -> None:
        sleeps.append(seconds)

    return record
