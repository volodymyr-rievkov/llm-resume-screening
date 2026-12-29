async def test_health_answers_ok_without_touching_the_database(http, repo):
    response = await http.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert repo.mock_calls == []
