from typing import Any

import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.domain.models import Resume, ResumeStatus
from llm_resume_screening.services import resumes_service
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.resumes_service import AddResumeResult
from tests.shared.factories.domain import RatingFactory, ResumeFactory


def _url(session, suffix: str = "") -> str:
    return f"/api/sessions/{session.id}/resumes{suffix}"


def _out(resume: Resume) -> dict[str, Any]:
    return {
        "id": resume.id,
        "filename": resume.filename,
        "char_count": len(resume.text),
        "shortened": resume.shortened,
        "status": resume.status.value,
        "error": resume.error,
    }


@pytest.mark.parametrize(("duplicate", "status"), [(False, 201), (True, 200)])
async def test_post_returns_201_for_new_and_200_for_duplicate(  # noqa: PLR0913, PLR0917 - one fixture per collaborator
    http, mocker: MockerFixture, repo, settings, use_session, duplicate, status
):
    session = use_session()
    resume = ResumeFactory.build(text="resume text")
    add = mocker.patch.object(
        resumes_service, "add_resume", return_value=AddResumeResult(resume=resume, duplicate=duplicate)
    )

    response = await http.post(_url(session), json={"filename": "cv.txt", "text": "raw text"})

    assert (response.status_code, response.json()) == (status, {"resume": _out(resume), "duplicate": duplicate})
    add.assert_awaited_once_with(repo, session, "cv.txt", "raw text", settings, shortened=False)


async def test_post_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    mocker.patch.object(resumes_service, "add_resume", side_effect=AppError(ErrorCode.TEXT_TOO_SHORT, "short"))

    response = await http.post(_url(session), json={"filename": "cv.txt", "text": "x"})

    assert (response.status_code, response.json()["detail"]["code"]) == (422, "text_too_short")


async def test_post_without_filename_keeps_default_validation_error(http, use_session):
    session = use_session()

    assert (await http.post(_url(session), json={"text": "x"})).status_code == 422


async def test_get_lists_resumes(http, repo, use_session):
    session = use_session()
    resumes = [ResumeFactory.build(status=ResumeStatus.FAILED, error="boom"), ResumeFactory.build(error=None)]
    repo.list_resumes.return_value = resumes

    response = await http.get(_url(session))

    assert (response.status_code, response.json()) == (200, [_out(r) for r in resumes])
    repo.list_resumes.assert_awaited_once_with(session.id)


async def test_get_text_returns_stored_text(http, repo, use_session):
    session = use_session()
    repo.get_resume.return_value = ResumeFactory.build(text="stored text")

    response = await http.get(_url(session, "/5/text"))

    assert (response.status_code, response.json()) == (200, {"text": "stored text"})
    repo.get_resume.assert_awaited_once_with(session.id, 5)


async def test_get_text_of_unknown_resume_is_not_found(http, repo, use_session):
    session = use_session()
    repo.get_resume.return_value = None

    response = await http.get(_url(session, "/5/text"))

    assert (response.status_code, response.json()["detail"]["code"]) == (404, "resume_not_found")


async def test_delete_returns_204(http, mocker: MockerFixture, repo, use_session):
    session = use_session()
    delete = mocker.patch.object(resumes_service, "delete_resume")

    response = await http.delete(_url(session, "/5"))

    assert (response.status_code, response.content) == (204, b"")
    delete.assert_awaited_once_with(repo, session, 5)


async def test_delete_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    mocker.patch.object(resumes_service, "delete_resume", side_effect=AppError(ErrorCode.RESUME_PROCESSING, "busy"))

    response = await http.delete(_url(session, "/5"))

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "resume_processing")


async def test_there_is_no_retry_route(http, runner, use_session):
    session = use_session()

    response = await http.post(_url(session, "/5/retry"))

    assert response.status_code == 404
    runner.start.assert_not_called()


@pytest.mark.parametrize(
    ("body", "filename", "text"),
    [
        (rb'{"filename": "a\ud800b", "text": "raw"}', "a\ufffdb", "raw"),
        (rb'{"filename": "cv.txt", "text": "a\ud800b"}', "cv.txt", "a\ufffdb"),
    ],
)
async def test_post_replaces_lone_surrogates(  # noqa: PLR0913, PLR0917 - fixtures + params
    http, mocker: MockerFixture, repo, settings, use_session, body, filename, text
):
    session = use_session()
    add = mocker.patch.object(
        resumes_service, "add_resume", return_value=AddResumeResult(resume=ResumeFactory.build(), duplicate=False)
    )

    response = await http.post(_url(session), content=body, headers={"content-type": "application/json"})

    assert response.status_code == 201
    add.assert_awaited_once_with(repo, session, filename, text, settings, shortened=False)


async def test_post_forwards_the_shortened_flag(http, mocker: MockerFixture, repo, settings, use_session):
    session = use_session()
    resume = ResumeFactory.build(shortened=True)
    add = mocker.patch.object(
        resumes_service, "add_resume", return_value=AddResumeResult(resume=resume, duplicate=False)
    )

    response = await http.post(_url(session), json={"filename": "cv.txt", "text": "raw", "shortened": True})

    assert response.json()["resume"]["shortened"] is True
    add.assert_awaited_once_with(repo, session, "cv.txt", "raw", settings, shortened=True)


async def test_get_quotes_locates_the_confirmed_quotes_of_this_resume(http, repo, use_session):
    session = use_session()
    resume = ResumeFactory.build(text="\U0001f600 Python developer, speaks English")
    repo.get_resume.return_value = resume

    def rating(requirement_id: int, **kwargs: Any):
        values: dict[str, Any] = {"resume_id": resume.id, "requirement_id": requirement_id} | kwargs
        return RatingFactory.build(**values)

    repo.list_ratings.return_value = [
        rating(1, quote="Python developer"),
        rating(2, rating=1, quote="speaks English"),
        rating(3, quote="Python", evidence_confirmed=False),
        rating(4, rating=0, quote="Python"),
        rating(5, quote=None),
        rating(6, quote="not in the text"),
        rating(7, resume_id=resume.id + 1, quote="Python"),
    ]

    response = await http.get(_url(session, f"/{resume.id}/quotes"))

    assert (response.status_code, response.json()) == (
        200,
        [{"requirement_id": 1, "start": 2, "end": 18}, {"requirement_id": 2, "start": 20, "end": 34}],
    )
    repo.get_resume.assert_awaited_once_with(session.id, resume.id)
    repo.list_ratings.assert_awaited_once_with(session.id)


async def test_get_quotes_of_a_resume_not_evaluated_is_empty(http, repo, use_session):
    session = use_session()
    repo.get_resume.return_value = ResumeFactory.build()
    repo.list_ratings.return_value = []

    response = await http.get(_url(session, "/5/quotes"))

    assert (response.status_code, response.json()) == (200, [])


async def test_get_quotes_of_unknown_or_foreign_resume_is_not_found(http, repo, use_session):
    session = use_session()
    repo.get_resume.return_value = None

    response = await http.get(_url(session, "/5/quotes"))

    assert (response.status_code, response.json()["detail"]["code"]) == (404, "resume_not_found")
    repo.get_resume.assert_awaited_once_with(session.id, 5)
    repo.list_ratings.assert_not_called()
