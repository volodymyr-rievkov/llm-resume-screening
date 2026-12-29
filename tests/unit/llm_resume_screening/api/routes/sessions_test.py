from tests.shared.factories.domain import RequirementFactory, SessionFactory


async def test_create_session_returns_201_and_id(http, repo):
    session = SessionFactory.build()
    repo.create_session.return_value = session

    response = await http.post("/api/sessions")

    assert (response.status_code, response.json()) == (201, {"session_id": session.id})


async def test_get_session_reports_state(http, repo, use_session):
    session = use_session(vacancy_text="vacancy")
    repo.count_resumes.return_value = 3
    repo.list_requirements.return_value = RequirementFactory.batch(2)

    response = await http.get(f"/api/sessions/{session.id}")

    assert response.status_code == 200
    assert response.json() == {
        "session_id": session.id,
        "has_vacancy": True,
        "requirement_count": 2,
        "resume_count": 3,
        "extracting": False,
        "extraction_failed": False,
    }
    repo.count_resumes.assert_awaited_once_with(session.id)
    repo.list_requirements.assert_awaited_once_with(session.id)


async def test_get_session_without_vacancy(http, repo, use_session):
    session = use_session(vacancy_text=None)
    repo.count_resumes.return_value = 0
    repo.list_requirements.return_value = []

    body = (await http.get(f"/api/sessions/{session.id}")).json()

    assert (body["has_vacancy"], body["requirement_count"], body["resume_count"]) == (False, 0, 0)
    assert body.keys() == {
        "session_id",
        "has_vacancy",
        "requirement_count",
        "resume_count",
        "extracting",
        "extraction_failed",
    }


async def test_delete_session_cancels_runner_first(http, repo, runner, use_session):
    session = use_session()
    repo.delete_session.side_effect = lambda _id: runner.cancel.assert_awaited_once_with(session.id)

    response = await http.delete(f"/api/sessions/{session.id}")

    assert (response.status_code, response.content) == (204, b"")
    repo.delete_session.assert_awaited_once_with(session.id)


async def test_unknown_session_returns_spec_error_body(http, repo):
    repo.get_session.return_value = None

    response = await http.get("/api/sessions/missing")

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "session_not_found"
    assert set(response.json()["detail"]) == {"code", "message"}
