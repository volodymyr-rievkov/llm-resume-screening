import pytest

from llm_resume_screening.domain.models import ResumeStatus
from tests.shared.factories.domain import ResumeFactory


def _url(session) -> str:
    return f"/api/sessions/{session.id}/evaluation"


async def test_start_requires_approved_requirements(http, repo, runner, use_session):
    session = use_session(requirements_approved=False)

    response = await http.post(_url(session))

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "requirements_not_approved")
    repo.requeue_failed.assert_not_called()
    runner.start.assert_not_called()


async def test_start_runs_runner_and_returns_202(http, runner, use_session):
    session = use_session(requirements_approved=True)

    response = await http.post(_url(session))

    assert (response.status_code, response.content) == (202, b"")
    runner.start.assert_called_once_with(session.id)


async def test_start_queues_failed_resumes_before_the_runner_inside_the_lock(http, repo, runner, locks, use_session):
    session = use_session(requirements_approved=True)
    repo.requeue_failed.side_effect = lambda _id: locks.events.append("requeue")
    runner.start.side_effect = lambda _id: locks.events.append("start")

    await http.post(_url(session))

    assert locks.events == ["enter", "requeue", "start", "exit"]
    repo.requeue_failed.assert_awaited_once_with(session.id)


@pytest.mark.parametrize("running", [True, False])
async def test_status_counts_resumes_by_status(http, repo, runner, use_session, running):
    session = use_session()
    statuses = [
        ResumeStatus.PENDING,
        ResumeStatus.DONE,
        ResumeStatus.DONE,
        ResumeStatus.FAILED,
        ResumeStatus.PROCESSING,
    ]
    repo.list_resumes.return_value = [ResumeFactory.build(status=status) for status in statuses]
    runner.is_running.return_value = running

    response = await http.get(_url(session))

    assert response.status_code == 200
    assert response.json() == {"running": running, "pending": 1, "processing": 1, "done": 2, "failed": 1}
    runner.is_running.assert_called_once_with(session.id)


async def test_status_without_resumes_is_all_zero(http, repo, runner, use_session):
    session = use_session()
    repo.list_resumes.return_value = []
    runner.is_running.return_value = False

    assert (await http.get(_url(session))).json() == {
        "running": False,
        "pending": 0,
        "processing": 0,
        "done": 0,
        "failed": 0,
    }
