import pytest

from llm_resume_screening.domain.models import Session
from llm_resume_screening.text.cleaning import clean_text
from tests.shared.constants import MAX_TEXT_CHARS, MIN_TEXT_CHARS

VALID = "  Senior   Python\r\ndeveloper wanted  "


def _url(session: Session) -> str:
    return f"/api/sessions/{session.id}/vacancy"


async def test_put_cleans_checks_and_stores(http, repo, runner, use_session):
    session = use_session(vacancy_text=None)
    cleaned = clean_text(VALID)

    response = await http.put(_url(session), json={"text": VALID})

    assert (response.status_code, response.json()) == (200, {"name": "", "char_count": len(cleaned), "changed": True})
    repo.set_vacancy.assert_awaited_once_with(session.id, "", cleaned)
    runner.cancel.assert_not_awaited()


@pytest.mark.parametrize(
    ("text", "code"),
    [("x" * (MIN_TEXT_CHARS - 1), "text_too_short"), ("x" * (MAX_TEXT_CHARS + 1), "text_too_long")],
)
async def test_put_rejects_bad_length(http, repo, use_session, text, code):
    session = use_session(vacancy_text=None)

    response = await http.put(_url(session), json={"text": text})

    assert (response.status_code, response.json()["detail"]["code"]) == (422, code)
    repo.set_vacancy.assert_not_awaited()


@pytest.mark.parametrize("body", [{"text": VALID}, {"text": VALID, "replace": False}])
async def test_put_over_existing_vacancy_needs_replace(http, repo, runner, use_session, body):
    session = use_session(vacancy_text="old")

    response = await http.put(_url(session), json=body)

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "vacancy_exists")
    repo.set_vacancy.assert_not_awaited()
    runner.cancel.assert_not_awaited()


async def test_put_replace_cancels_runner_then_replaces(http, repo, runner, use_session):
    session = use_session(vacancy_text="old")
    repo.set_vacancy.side_effect = lambda *_: runner.cancel.assert_awaited_once_with(session.id)

    response = await http.put(_url(session), json={"text": VALID, "replace": True})

    assert (response.status_code, response.json()["changed"]) == (200, True)
    repo.set_vacancy.assert_awaited_once_with(session.id, "", clean_text(VALID))


@pytest.mark.parametrize("body_extra", [{}, {"replace": False}, {"replace": True}])
@pytest.mark.parametrize("sent", [VALID, clean_text(VALID)])
async def test_put_same_text_is_a_noop(http, repo, runner, use_session, body_extra, sent):  # noqa: PLR0913, PLR0917 - fixtures + params
    cleaned = clean_text(VALID)
    session = use_session(vacancy_text=cleaned)

    response = await http.put(_url(session), json={"text": sent, **body_extra})

    assert (response.status_code, response.json()) == (200, {"name": "", "char_count": len(cleaned), "changed": False})
    repo.set_vacancy.assert_not_awaited()
    repo.set_vacancy_name.assert_awaited_once_with(session.id, "")
    runner.cancel.assert_not_awaited()


async def test_put_replace_without_existing_vacancy_just_stores(http, repo, runner, use_session):
    session = use_session(vacancy_text=None)

    response = await http.put(_url(session), json={"text": VALID, "replace": True})

    assert response.status_code == 200
    repo.set_vacancy.assert_awaited_once()
    runner.cancel.assert_not_awaited()


async def test_put_without_text_keeps_default_validation_error(http, use_session):
    session = use_session()

    assert (await http.put(_url(session), json={})).status_code == 422


async def test_get_returns_vacancy_text(http, use_session):
    session = use_session(vacancy_name="Backend", vacancy_text="the vacancy")

    response = await http.get(_url(session))

    assert (response.status_code, response.json()) == (200, {"name": "Backend", "text": "the vacancy"})


async def test_get_without_vacancy_is_no_vacancy(http, use_session):
    session = use_session(vacancy_text=None)

    response = await http.get(_url(session))

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "no_vacancy")


async def test_put_replaces_a_lone_surrogate(http, repo, use_session):
    session = use_session(vacancy_text=None)

    response = await http.put(
        _url(session), content=rb'{"text": "Python \ud800 developer"}', headers={"content-type": "application/json"}
    )

    assert response.status_code == 200
    repo.set_vacancy.assert_awaited_once_with(session.id, "", "Python \ufffd developer")


@pytest.mark.parametrize(("sent", "stored"), [("  Backend developer  ", "Backend developer"), (" \t\n ", ""), ("", "")])
async def test_put_stores_the_stripped_name_and_returns_it(http, repo, use_session, sent, stored):
    session = use_session(vacancy_text=None)

    response = await http.put(_url(session), json={"name": sent, "text": VALID})

    assert (response.status_code, response.json()["name"]) == (200, stored)
    repo.set_vacancy.assert_awaited_once_with(session.id, stored, clean_text(VALID))


async def test_put_same_text_with_a_new_name_stores_only_the_name(http, repo, runner, use_session):
    cleaned = clean_text(VALID)
    session = use_session(vacancy_name="Old", vacancy_text=cleaned)

    response = await http.put(_url(session), json={"name": "New", "text": VALID})

    assert response.json() == {"name": "New", "char_count": len(cleaned), "changed": False}
    repo.set_vacancy_name.assert_awaited_once_with(session.id, "New")
    repo.set_vacancy.assert_not_awaited()
    runner.cancel.assert_not_awaited()


@pytest.mark.parametrize(("sent", "stored"), [("  New name ", "New name"), ("   ", ""), ("x" * 100, "x" * 100)])
async def test_patch_stores_the_stripped_name(http, repo, runner, use_session, sent, stored):  # noqa: PLR0913, PLR0917 - fixtures + params
    session = use_session(vacancy_text="the vacancy")

    response = await http.patch(_url(session), json={"name": sent})

    assert (response.status_code, response.json()) == (200, {"name": stored})
    repo.set_vacancy_name.assert_awaited_once_with(session.id, stored)
    runner.cancel.assert_not_awaited()


async def test_patch_without_vacancy_is_no_vacancy(http, repo, use_session):
    session = use_session(vacancy_text=None)

    response = await http.patch(_url(session), json={"name": "x"})

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "no_vacancy")
    repo.set_vacancy_name.assert_not_awaited()


@pytest.mark.parametrize(("method", "extra"), [("PUT", {"text": VALID}), ("PATCH", {})])
async def test_name_over_the_limit_keeps_default_validation_error(http, repo, use_session, method, extra):
    session = use_session(vacancy_text="the vacancy")

    response = await http.request(method, _url(session), json={"name": "x" * 101, **extra})

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)
    repo.set_vacancy.assert_not_awaited()
    repo.set_vacancy_name.assert_not_awaited()


async def test_patch_replaces_a_lone_surrogate_in_the_name(http, repo, use_session):
    session = use_session(vacancy_text="the vacancy")

    response = await http.patch(
        _url(session), content=rb'{"name": "Dev \ud800"}', headers={"content-type": "application/json"}
    )

    assert (response.status_code, response.json()) == (200, {"name": "Dev \ufffd"})
    repo.set_vacancy_name.assert_awaited_once_with(session.id, "Dev \ufffd")
