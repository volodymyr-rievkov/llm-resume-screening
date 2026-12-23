import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pytest_mock import MockerFixture

from llm_resume_screening.api import app as app_module
from llm_resume_screening.api.app import create_app
from llm_resume_screening.api.dependencies import (
    get_active_session,
    get_evaluation_client,
    get_extraction_client,
    get_repository,
    get_runner,
)
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Session
from tests.shared.factories.domain import SessionFactory
from tests.shared.fake_llm import FakeLlmClient
from tests.unit.mocks import make_runner


@pytest.fixture
def runner(mocker: MockerFixture) -> Any:
    return make_runner(mocker)


@pytest.fixture
def extraction_client() -> FakeLlmClient:
    return FakeLlmClient([])


@pytest.fixture
def evaluation_client() -> FakeLlmClient:
    return FakeLlmClient([])


@pytest.fixture
def app(
    settings: Settings, repo: Any, runner: Any, extraction_client: FakeLlmClient, evaluation_client: FakeLlmClient
) -> FastAPI:
    app = create_app(settings, extraction_client=extraction_client, evaluation_client=evaluation_client)
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_runner] = lambda: runner
    app.dependency_overrides[get_extraction_client] = lambda: extraction_client
    app.dependency_overrides[get_evaluation_client] = lambda: evaluation_client
    return app


@pytest.fixture
async def http(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
def use_session(app: FastAPI) -> Callable[..., Session]:
    """Make `get_active_session` return a built session (kwargs go to the factory)."""

    def install(**kwargs: Any) -> Session:
        session = SessionFactory.build(**kwargs)
        app.dependency_overrides[get_active_session] = lambda: session
        return session

    return install


@pytest.fixture
def db(mocker: MockerFixture, repo: Any) -> SimpleNamespace:
    """Patch `connect` and `Repository` in the app module for lifespan tests."""
    conn = mocker.AsyncMock()
    return SimpleNamespace(
        conn=conn,
        connect=mocker.patch.object(app_module, "connect", return_value=conn),
        repository_class=mocker.patch.object(app_module, "Repository", return_value=repo),
    )


@pytest.fixture
def forever() -> Callable[[float], Awaitable[None]]:
    """A sleep that never returns, so the cleanup loop stays parked."""

    async def sleep(_seconds: float) -> None:
        await asyncio.Event().wait()

    return sleep
