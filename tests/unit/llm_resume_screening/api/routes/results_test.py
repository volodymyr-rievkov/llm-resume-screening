from pytest_mock import MockerFixture

from llm_resume_screening.api.routes import results as results_module
from llm_resume_screening.domain.models import Group, ResumeStatus
from llm_resume_screening.services.csv_export import HEADER
from llm_resume_screening.services.results_service import CandidateResult, PendingCandidate, Results


def _url(session, suffix: str = "") -> str:
    return f"/api/sessions/{session.id}/results{suffix}"


def _results() -> Results:
    return Results(
        evaluated=[
            CandidateResult(
                resume_id=1,
                filename="a.txt",
                shortened=True,
                model="m",
                rank=1,
                group=Group.ALL_CRITICAL_MET,
                score=0.5,
                counts={},
                unconfirmed_count=0,
                ratings=[],
            )
        ],
        not_evaluated=[
            PendingCandidate(
                resume_id=2, filename="Іван.txt", shortened=False, status=ResumeStatus.FAILED, error="boom"
            )
        ],
    )


async def test_get_results_builds_from_repository_and_session(http, mocker: MockerFixture, repo, use_session):
    session = use_session()
    results = _results()
    build = mocker.patch.object(results_module, "build_results", return_value=results)

    response = await http.get(_url(session))

    assert (response.status_code, response.json()) == (200, results.model_dump(mode="json"))
    (call,) = build.await_args_list  # GET routes read the unlocked session
    called_repo, called_session = call.args
    assert (called_repo, called_session.id) == (repo, session.id)


async def test_get_csv_has_headers_bom_and_rows(http, mocker: MockerFixture, use_session):
    session = use_session()
    mocker.patch.object(results_module, "build_results", return_value=_results())

    response = await http.get(_url(session, ".csv"))

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="results.csv"'
    assert response.content.startswith(b"\xef\xbb\xbf")
    text = response.content.decode("utf-8-sig")
    assert text.startswith(",".join(HEADER) + "\r\n")
    assert "Іван.txt" in text
    assert "boom" in text
