import pytest

from llm_resume_screening.domain.models import ResumeStatus
from llm_resume_screening.domain.rules import allowed_chars
from tests.shared.factories.domain import RequirementFactory, ResumeFactory


def _url(session) -> str:
    return f"/api/sessions/{session.id}/evaluation"


@pytest.mark.parametrize("flags", [[], [False, False]], ids=["no_requirements", "all_excluded"])
async def test_start_requires_an_included_requirement(http, repo, runner, use_session, flags):
    session = use_session()
    repo.list_requirements.return_value = [RequirementFactory.build(included=flag) for flag in flags]

    response = await http.post(_url(session))

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "no_included_requirements",
        "message": "Include at least one requirement before evaluating.",
    }
    repo.list_requirements.assert_awaited_once_with(session.id)
    repo.requeue_failed.assert_not_called()
    runner.start.assert_not_called()


async def test_start_with_an_over_long_included_requirement(http, repo, runner, settings, use_session):
    session = use_session()
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    repo.list_requirements.return_value = [RequirementFactory.build(included=True, text="x" * (limit + 10))]

    assert (await http.post(_url(session))).status_code == 202
    runner.start.assert_called_once_with(session.id)


@pytest.mark.usefixtures("included")
async def test_start_runs_runner_and_returns_202(http, runner, use_session):
    session = use_session()

    response = await http.post(_url(session))

    assert (response.status_code, response.content) == (202, b"")
    runner.start.assert_called_once_with(session.id)


@pytest.mark.usefixtures("included")
async def test_start_queues_failed_resumes_before_the_runner_inside_the_lock(http, repo, runner, locks, use_session):
    session = use_session()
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


@pytest.mark.usefixtures("included")
async def test_restart_cancels_and_clears_before_queueing_and_starting(http, repo, runner, locks, use_session):
    session = use_session()
    runner.cancel.side_effect = lambda _id: locks.events.append("cancel")
    repo.clear_ratings.side_effect = lambda _id: locks.events.append("clear")
    repo.requeue_failed.side_effect = lambda _id: locks.events.append("requeue")
    runner.start.side_effect = lambda _id: locks.events.append("start")

    response = await http.post(_url(session), json={"restart": True})

    assert response.status_code == 202
    assert locks.events == ["enter", "cancel", "clear", "requeue", "start", "exit"]
    runner.cancel.assert_awaited_once_with(session.id)
    repo.clear_ratings.assert_awaited_once_with(session.id)


@pytest.mark.parametrize("body", [None, {}, {"restart": False}], ids=["no_body", "empty", "false"])
@pytest.mark.usefixtures("included")
async def test_without_restart_the_ratings_stay(http, repo, runner, use_session, body):
    session = use_session()

    response = await http.post(_url(session), json=body)

    assert response.status_code == 202
    runner.cancel.assert_not_called()
    repo.clear_ratings.assert_not_called()
    runner.start.assert_called_once_with(session.id)


async def test_restart_without_an_included_requirement_clears_nothing(http, repo, runner, use_session):
    session = use_session()
    repo.list_requirements.return_value = []

    response = await http.post(_url(session), json={"restart": True})

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "no_included_requirements")
    runner.cancel.assert_not_called()
    repo.clear_ratings.assert_not_called()
    runner.start.assert_not_called()
