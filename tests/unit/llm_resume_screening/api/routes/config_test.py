from llm_resume_screening.domain.rules import (
    CATEGORY_LIMITS,
    CATEGORY_WEIGHTS,
    MAX_REQUIREMENT_CHARS,
    MAX_VACANCY_NAME_CHARS,
)
from llm_resume_screening.text.extraction import SUPPORTED_EXTENSIONS


async def test_config_reports_every_limit_of_the_settings_and_rules(http, repo, settings):
    settings.max_file_bytes = 111
    settings.min_text_chars = 7
    settings.max_text_chars = 222
    settings.max_resumes_per_session = 4
    settings.session_ttl_hours = 1.5

    response = await http.get("/api/config")

    assert response.status_code == 200
    assert response.json() == {
        "file_extensions": sorted(SUPPORTED_EXTENSIONS),
        "max_file_bytes": 111,
        "min_text_chars": 7,
        "max_text_chars": 222,
        "max_requirement_chars": MAX_REQUIREMENT_CHARS,
        "max_vacancy_name_chars": MAX_VACANCY_NAME_CHARS,
        "max_resumes_per_session": 4,
        "session_ttl_seconds": 5400.0,
        "categories": {c.value: {"limit": CATEGORY_LIMITS[c], "weight": CATEGORY_WEIGHTS[c]} for c in CATEGORY_LIMITS},
    }
    assert repo.mock_calls == []
