import json
from collections.abc import Sequence
from typing import Any

import pytest

from llm_resume_screening.domain.models import Category, RatingDraft
from llm_resume_screening.domain.rules import allowed_chars
from llm_resume_screening.llm.client import LlmError, LlmProviderError, LlmRateLimitError, LlmTransientError
from llm_resume_screening.llm.prompts import build_evaluation_system, build_evaluation_user
from llm_resume_screening.llm.retry import Sleep
from llm_resume_screening.services.resume_evaluator import (
    EvaluationOutcome,
    evaluate_resume,
)
from tests.shared.factories.domain import RatingDraftFactory, RequirementFactory
from tests.shared.factories.settings import SettingsFactory
from tests.shared.fake_llm import FakeLlmClient
from tests.shared.llm_responses import ratings_json, schema_ids

RESUME = "Senior Python developer with Django experience. Led a team of five engineers."
CRITICAL = Category.CRITICAL
MUST_HAVE = Category.MUST_HAVE
NICE = Category.NICE_TO_HAVE
REQUIREMENTS = [
    RequirementFactory.build(id=11, position=1, category=CRITICAL),
    RequirementFactory.build(id=12, position=2, category=CRITICAL),
]
GOOD_1 = ("R1", 2, "Uses Python", "Python developer")
GOOD_2 = ("R2", 1, "Some leadership", "Led a team")
FIXED_2 = ("R2", 1, "Fixed", "Led a team")
EXPLANATION_REASON = "explanation is empty or longer than 200 characters"
QUOTE_MISSING_REASON = "quote is required for ratings 1 and 2"
QUOTE_LONG_REASON = "quote is longer than 150 characters"
QUOTE_NOT_FOUND_REASON = "quote is not an exact substring of the resume"
FAILED_MESSAGE = "The model did not return a valid rating and explanation for every requirement after retries."

MISSING = None
EXPLANATION_EMPTY = ("R2", 1, "  ", "Led a team")
EXPLANATION_LONG = ("R2", 1, "e" * 211, "Led a team")
QUOTE_NONE = ("R2", 2, "ok", None)
QUOTE_BLANK = ("R2", 2, "ok", "   ")
QUOTE_LONG = ("R2", 2, "ok", "q" * 158)
QUOTE_ABSENT = ("R2", 2, "ok", "not in the resume")

BAD_AND_REASON = [
    pytest.param(MISSING, "no rating given", id="missing"),
    pytest.param(QUOTE_NONE, QUOTE_MISSING_REASON, id="quote_none"),
    pytest.param(QUOTE_BLANK, QUOTE_MISSING_REASON, id="quote_blank"),
    pytest.param(QUOTE_LONG, QUOTE_LONG_REASON, id="quote_too_long"),
    pytest.param(QUOTE_ABSENT, QUOTE_NOT_FOUND_REASON, id="quote_not_found"),
    pytest.param(EXPLANATION_EMPTY, EXPLANATION_REASON, id="explanation_empty"),
    pytest.param(EXPLANATION_LONG, EXPLANATION_REASON, id="explanation_too_long"),
]
QUOTE_PROBLEMS = [
    pytest.param(QUOTE_NONE, None, id="quote_none"),
    pytest.param(QUOTE_BLANK, None, id="quote_blank"),
    pytest.param(QUOTE_LONG, "q" * 158, id="quote_too_long"),
    pytest.param(QUOTE_ABSENT, "not in the resume", id="quote_not_found"),
]
FATAL_PROBLEMS = [
    pytest.param(MISSING, id="missing"),
    pytest.param(EXPLANATION_EMPTY, id="explanation_empty"),
]


def _response(*items: tuple[str, int, str, str | None] | None) -> str:
    return ratings_json(*(item for item in items if item is not None))


async def _outcome(
    responses: Sequence[str | LlmError],
    sleep: Sleep,
    requirements: Sequence[Any] = REQUIREMENTS,
    resume: str = RESUME,
    **settings: Any,
) -> tuple[EvaluationOutcome, FakeLlmClient]:
    client = FakeLlmClient(responses)
    outcome = await evaluate_resume(client, requirements, resume, SettingsFactory.build(**settings), sleep)
    return outcome, client


async def _run(
    responses: Sequence[str | LlmError], sleep: Sleep, **options: Any
) -> tuple[list[RatingDraft], FakeLlmClient]:
    """The ratings of an evaluation that must fully succeed."""
    outcome, client = await _outcome(responses, sleep, **options)
    assert (outcome.error, outcome.rate_limited) == (None, False)
    return outcome.ratings, client


def _draft(requirement_id: int, rating: int, explanation: str, quote: str | None, confirmed: bool = True):
    return RatingDraftFactory.build(
        requirement_id=requirement_id,
        rating=rating,
        explanation=explanation,
        quote=quote,
        evidence_confirmed=confirmed,
    )


def _requested_ids(user: str) -> list[str]:
    payload = json.loads(user.split("Requirements:\n")[1].split("\n\n<resume>", maxsplit=1)[0])
    return [item["id"] for item in payload]


async def test_all_valid_one_call_maps_ids_back(sleep):
    result, client = await _run([_response(GOOD_1, ("R2", 0, "Absent", None))], sleep)

    assert len(client.requests) == 1
    assert result == [_draft(11, 2, "Uses Python", "Python developer"), _draft(12, 0, "Absent", None)]


async def test_first_request_uses_prompts_and_schema(sleep):
    settings = SettingsFactory.build()
    _, client = await _run([_response(GOOD_1, GOOD_2)], sleep)

    request = client.requests[0]
    assert request.schema_name == "ratings"
    assert request.system == build_evaluation_system(settings)
    assert request.user == build_evaluation_user(list(zip(["R1", "R2"], REQUIREMENTS, strict=True)), RESUME, settings)
    assert schema_ids(request.schema, "ratings") == ["R1", "R2"]


async def test_requirements_sent_by_category_then_position_and_output_in_send_order(sleep):
    nice = RequirementFactory.build(id=1, position=1, category=NICE, text="t1")
    must_2 = RequirementFactory.build(id=2, position=2, category=MUST_HAVE, text="t2")
    critical_3 = RequirementFactory.build(id=3, position=3, category=CRITICAL, text="t3")
    critical_1 = RequirementFactory.build(id=4, position=1, category=CRITICAL, text="t4")
    must_1 = RequirementFactory.build(id=5, position=1, category=MUST_HAVE, text="t5")
    reply = [(f"R{n}", 2, f"e{n}", "Python developer") for n in (5, 4, 3, 2, 1)]

    result, client = await _run(
        [ratings_json(*reply)], sleep, requirements=[nice, must_2, critical_3, critical_1, must_1]
    )

    user = client.requests[0].user
    assert _requested_ids(user) == ["R1", "R2", "R3", "R4", "R5"]
    assert [user.index(f'"{text}"') for text in ("t4", "t3", "t5", "t2", "t1")] == sorted(
        user.index(f'"{text}"') for text in ("t4", "t3", "t5", "t2", "t1")
    )
    assert [(d.requirement_id, d.explanation) for d in result] == [
        (4, "e1"),
        (3, "e2"),
        (5, "e3"),
        (2, "e4"),
        (1, "e5"),
    ]


@pytest.mark.parametrize(("bad", "reason"), BAD_AND_REASON)
async def test_each_problem_alone_retries_only_that_id_with_reason(sleep, bad, reason):
    result, client = await _run([_response(GOOD_1, bad), _response(FIXED_2)], sleep)

    assert len(client.requests) == 2
    retry = client.requests[1]
    assert schema_ids(retry.schema, "ratings") == ["R2"]
    assert _requested_ids(retry.user) == ["R2"]
    assert f"R2: {reason}" in retry.user
    assert result == [_draft(11, 2, "Uses Python", "Python developer"), _draft(12, 1, "Fixed", "Led a team")]


async def test_several_problems_on_one_id_all_reported(sleep):
    _, client = await _run([_response(GOOD_1, ("R2", 2, "", "q" * 158)), _response(FIXED_2)], sleep)

    assert f"R2: {EXPLANATION_REASON}, {QUOTE_LONG_REASON}" in client.requests[1].user


@pytest.mark.parametrize(("bad", "quote"), QUOTE_PROBLEMS)
async def test_quote_problem_never_fixed_is_accepted_unconfirmed(sleep, bad, quote):
    result, client = await _run([_response(GOOD_1, bad)] * 3, sleep)

    assert len(client.requests) == 3
    assert result == [_draft(11, 2, "Uses Python", "Python developer"), _draft(12, 2, "ok", quote, confirmed=False)]


async def test_quote_too_long_never_fixed_is_confirmed_when_it_is_in_the_resume(sleep):
    long_quote = QUOTE_LONG[3]

    result, client = await _run([_response(GOOD_1, QUOTE_LONG)] * 3, sleep, resume=f"{RESUME} {long_quote}")

    assert len(client.requests) == 3
    assert result[1] == _draft(12, 2, "ok", long_quote, confirmed=True)


async def test_no_retries_means_single_call_and_unconfirmed(sleep):
    result, client = await _run([_response(GOOD_1, QUOTE_ABSENT)], sleep, evaluation_llm_validation_retries=0)

    assert len(client.requests) == 1
    assert result[1].evidence_confirmed is False


@pytest.mark.parametrize("bad", FATAL_PROBLEMS)
async def test_missing_or_empty_explanation_never_fixed_leaves_only_that_requirement_unrated(sleep, bad):
    outcome, client = await _outcome([_response(GOOD_1, bad)] * 3, sleep)

    assert len(client.requests) == 3
    assert outcome.ratings == [_draft(11, 2, "Uses Python", "Python developer")]
    assert (outcome.error, outcome.rate_limited) == (FAILED_MESSAGE, False)


async def test_unrated_requirement_next_to_quote_problem_keeps_the_unconfirmed_rating(sleep):
    response = _response(("R1", 2, "ok", "not there"), MISSING)

    outcome, _ = await _outcome([response] * 3, sleep)

    assert outcome.ratings == [_draft(11, 2, "ok", "not there", confirmed=False)]
    assert (outcome.error, outcome.rate_limited) == (FAILED_MESSAGE, False)


async def test_quote_problem_item_then_missing_on_last_response_is_accepted_unconfirmed(sleep):
    result, _ = await _run([_response(GOOD_1, QUOTE_ABSENT), _response(), _response()], sleep)

    assert result[1] == _draft(12, 2, "ok", "not in the resume", confirmed=False)


async def test_long_explanation_then_missing_is_accepted_uncut_and_confirmed(sleep):
    result, _ = await _run([_response(GOOD_1, EXPLANATION_LONG), _response(), _response()], sleep)

    assert result[1] == _draft(12, 1, "e" * 211, "Led a team", confirmed=True)


async def test_empty_explanation_then_missing_leaves_that_requirement_unrated(sleep):
    outcome, _ = await _outcome([_response(GOOD_1, EXPLANATION_EMPTY), _response(), _response()], sleep)

    assert [d.requirement_id for d in outcome.ratings] == [11]
    assert (outcome.error, outcome.rate_limited) == (FAILED_MESSAGE, False)


async def test_id_never_rated_in_any_response_is_left_out(sleep):
    outcome, _ = await _outcome([_response(GOOD_1)] * 3, sleep)

    assert [d.requirement_id for d in outcome.ratings] == [11]
    assert (outcome.error, outcome.rate_limited) == (FAILED_MESSAGE, False)


@pytest.mark.parametrize(
    ("earlier", "expected"),
    [
        pytest.param(QUOTE_ABSENT, _draft(12, 2, "ok", "not in the resume", confirmed=False), id="quote_problem"),
        pytest.param(EXPLANATION_LONG, _draft(12, 1, "e" * 211, "Led a team"), id="long_explanation"),
    ],
)
async def test_later_empty_explanation_keeps_the_earlier_usable_item(sleep, earlier, expected):
    empty = _response(EXPLANATION_EMPTY)

    result, _ = await _run([_response(GOOD_1, earlier), empty, empty], sleep)

    assert result[1] == expected


async def test_one_of_three_never_usable_returns_the_other_two(sleep):
    requirements = [*REQUIREMENTS, RequirementFactory.build(id=13, position=3, category=CRITICAL)]
    third = ("R3", 0, "Absent", None)

    outcome, _ = await _outcome([_response(GOOD_1, third), _response(), _response()], sleep, requirements=requirements)

    assert [d.requirement_id for d in outcome.ratings] == [11, 13]
    assert (outcome.error, outcome.rate_limited) == (FAILED_MESSAGE, False)


async def test_no_requirements_gives_an_empty_outcome_without_a_call(sleep):
    outcome, client = await _outcome([], sleep, requirements=[])

    assert outcome == EvaluationOutcome(ratings=[], error=None, rate_limited=False)
    assert client.requests == []


RETRY_ERRORS = [
    pytest.param(LlmRateLimitError(3600), "Rate limit reached. Try again in 3600 s.", True, id="rate_limit"),
    pytest.param(LlmProviderError("boom"), "Provider error: boom", False, id="provider_error"),
]


@pytest.mark.parametrize(("error", "_message", "rate_limited"), RETRY_ERRORS)
async def test_error_on_a_retry_with_every_id_usable_is_not_a_failure(sleep, error, _message, rate_limited):
    outcome, _ = await _outcome([_response(GOOD_1, QUOTE_ABSENT), error], sleep)

    assert outcome.ratings == [
        _draft(11, 2, "Uses Python", "Python developer"),
        _draft(12, 2, "ok", "not in the resume", confirmed=False),
    ]
    assert (outcome.error, outcome.rate_limited) == (None, rate_limited)


@pytest.mark.parametrize(("error", "message", "rate_limited"), RETRY_ERRORS)
async def test_error_on_a_retry_with_one_id_unrated_returns_the_rest(sleep, error, message, rate_limited):
    outcome, _ = await _outcome([_response(GOOD_1), error], sleep)

    assert outcome.ratings == [_draft(11, 2, "Uses Python", "Python developer")]
    assert (outcome.error, outcome.rate_limited) == (message, rate_limited)


async def test_long_explanation_never_fixed_is_accepted_uncut(sleep):
    result, client = await _run([_response(GOOD_1, EXPLANATION_LONG)] * 3, sleep)

    assert len(client.requests) == 3
    assert result[1] == _draft(12, 1, "e" * 211, "Led a team", confirmed=True)


async def test_long_explanation_with_quote_problem_never_fixed_is_unconfirmed(sleep):
    bad = ("R2", 2, "e" * 211, "not in the resume")

    result, _ = await _run([_response(GOOD_1, bad)] * 3, sleep)

    assert result[1] == _draft(12, 2, "e" * 211, "not in the resume", confirmed=False)


async def test_invalid_last_response_after_quote_problem_item_accepts_earlier_item(sleep):
    result, _ = await _run([_response(GOOD_1, QUOTE_ABSENT), "bad", "bad"], sleep)

    assert result[1] == _draft(12, 2, "ok", "not in the resume", confirmed=False)


async def test_blank_quote_with_rating_never_fixed_is_none_and_unconfirmed(sleep):
    bad = ("R2", 1, "ok", " ")

    result, _ = await _run([_response(GOOD_1, bad)] * 3, sleep)

    assert result[1] == _draft(12, 1, "ok", None, confirmed=False)


async def test_never_any_valid_response_gives_no_ratings_and_an_error_after_all_attempts(sleep):
    outcome, client = await _outcome(["not json", json.dumps({"ratings": [{"requirement_id": "R1"}]}), "{}"], sleep)

    assert len(client.requests) == 3
    assert outcome == EvaluationOutcome(ratings=[], error=FAILED_MESSAGE, rate_limited=False)


async def test_invalid_response_consumes_attempt_and_repeats_request(sleep):
    result, client = await _run(["not json", _response(GOOD_1, GOOD_2)], sleep)

    assert len(client.requests) == 2
    assert client.requests[1] == client.requests[0]
    assert len(result) == 2


async def test_invalid_response_after_partial_keeps_pending_and_problems(sleep):
    result, client = await _run([_response(GOOD_1, QUOTE_ABSENT), "bad", _response(FIXED_2)], sleep)

    assert client.requests[2] == client.requests[1]
    assert f"R2: {QUOTE_NOT_FOUND_REASON}" in client.requests[2].user
    assert result[1].evidence_confirmed is True


async def test_attempts_shared_between_full_and_partial_requests(sleep):
    result, client = await _run([_response(GOOD_1, QUOTE_ABSENT), "bad"], sleep, evaluation_llm_validation_retries=1)

    assert len(client.requests) == 2
    assert result[1].evidence_confirmed is False


async def test_rating_zero_with_quote_gets_none_quote(sleep):
    result, client = await _run([_response(GOOD_1, ("R2", 0, "Absent", "whatever, not in resume"))], sleep)

    assert len(client.requests) == 1
    assert result[1] == _draft(12, 0, "Absent", None)


async def test_explanation_and_quote_are_stripped(sleep):
    result, _ = await _run([_response(("R1", 2, "  Good  ", "  Python developer  "), GOOD_2)], sleep)

    assert (result[0].explanation, result[0].quote, result[0].evidence_confirmed) == (
        "Good",
        "Python developer",
        True,
    )


async def test_first_duplicate_wins_even_if_later_is_invalid(sleep):
    result, client = await _run([_response(GOOD_1, GOOD_2, ("R1", 2, "dup", "not there"))], sleep)

    assert len(client.requests) == 1
    assert result[0].explanation == "Uses Python"


async def test_invalid_first_duplicate_is_not_rescued_by_later_valid_one(sleep):
    result, client = await _run([_response(GOOD_1, QUOTE_ABSENT, FIXED_2), _response(FIXED_2)], sleep)

    assert len(client.requests) == 2
    assert result[1].explanation == "Fixed"


async def test_unknown_ids_are_ignored(sleep):
    unknown = ("R9", 2, "x", "Python")

    result, client = await _run([_response(GOOD_1, unknown, GOOD_2)], sleep)

    assert len(client.requests) == 1
    assert [d.requirement_id for d in result] == [11, 12]


async def test_unknown_id_does_not_stand_in_for_missing_one(sleep):
    result, client = await _run([_response(GOOD_1, ("R9", 2, "x", "Python")), _response(FIXED_2)], sleep)

    assert _requested_ids(client.requests[1].user) == ["R2"]
    assert result[1].explanation == "Fixed"


@pytest.mark.parametrize("tolerance", [0, 5, 20])
async def test_length_boundary_accepted_without_retry(sleep, tolerance):
    settings = SettingsFactory.build(length_tolerance_percent=tolerance)
    explanation = "e" * allowed_chars(settings.max_explanation_chars, tolerance)
    quote = "q" * allowed_chars(settings.max_quote_chars, tolerance)

    result, client = await _run(
        [_response(("R1", 2, explanation, quote), GOOD_2)],
        sleep,
        resume=f"{RESUME} {quote}",
        length_tolerance_percent=tolerance,
    )

    assert len(client.requests) == 1
    assert (result[0].explanation, result[0].quote, result[0].evidence_confirmed) == (explanation, quote, True)


@pytest.mark.parametrize(
    ("tolerance", "field", "reason"),
    [
        (0, "explanation", EXPLANATION_REASON),
        (5, "explanation", EXPLANATION_REASON),
        (0, "quote", QUOTE_LONG_REASON),
        (5, "quote", QUOTE_LONG_REASON),
    ],
)
async def test_one_char_over_boundary_is_retried(sleep, tolerance, field, reason):
    settings = SettingsFactory.build(length_tolerance_percent=tolerance)
    limit = settings.max_explanation_chars if field == "explanation" else settings.max_quote_chars
    over = "x" * (allowed_chars(limit, tolerance) + 1)
    bad = ("R1", 2, over, "Python") if field == "explanation" else ("R1", 2, "ok", over)

    _, client = await _run(
        [_response(bad, GOOD_2), _response(("R1", 2, "ok", "Python"))],
        sleep,
        resume=f"{RESUME} {over}",
        length_tolerance_percent=tolerance,
    )

    assert len(client.requests) == 2
    assert f"R1: {reason}" in client.requests[1].user


async def test_length_between_base_limit_and_allowed_is_confirmed(sleep):
    explanation = "e" * 201
    quote = "q" * 151

    result, client = await _run(
        [_response(("R1", 2, explanation, quote), GOOD_2)],
        sleep,
        resume=f"{RESUME} {quote}",
        length_tolerance_percent=5,
    )

    assert len(client.requests) == 1
    assert result[0].evidence_confirmed is True


async def test_rate_limit_after_all_retries_returns_a_rate_limited_error(sleep, sleeps):
    responses = [LlmRateLimitError(3.0)] * 3

    outcome, _ = await _outcome(responses, sleep, evaluation_llm_max_retries=2)

    message = "Rate limit reached. Try again in 3 s."
    assert outcome == EvaluationOutcome(ratings=[], error=message, rate_limited=True)
    assert sleeps == [3.0, 3.0]


@pytest.mark.parametrize(
    ("hint", "message"),
    [(12.0, "Rate limit reached. Try again in 12 s."), (None, "Rate limit reached. Try again later.")],
)
async def test_rate_limit_message_is_shown_to_the_recruiter(sleep, hint, message):
    responses = [LlmRateLimitError(hint)] * 3

    outcome, _ = await _outcome(responses, sleep, evaluation_llm_max_retries=0, evaluation_llm_retry_wait_seconds=60)

    assert (outcome.error, outcome.rate_limited) == (message, True)


@pytest.mark.parametrize(
    ("error", "rate_limited"),
    [(LlmRateLimitError(3600), True), (LlmProviderError("boom"), False), (LlmTransientError("503"), False)],
    ids=["rate_limit", "provider_error", "transient_error"],
)
async def test_only_a_rate_limit_sets_rate_limited(sleep, error, rate_limited):
    outcome, _ = await _outcome([error], sleep, evaluation_llm_max_retries=0)

    assert (outcome.ratings, outcome.rate_limited) == ([], rate_limited)
    assert outcome.error is not None


async def test_transient_error_after_all_retries_is_a_plain_provider_failure(sleep, sleeps):
    responses = [LlmTransientError("503")] * 3

    outcome, _ = await _outcome(responses, sleep, evaluation_llm_max_retries=2)

    assert outcome == EvaluationOutcome(ratings=[], error="Provider error: 503", rate_limited=False)
    assert len(sleeps) == 2


async def test_rate_limit_wait_then_valid_response(sleep, sleeps):
    result, _ = await _run([LlmRateLimitError(3.0), _response(GOOD_1, GOOD_2)], sleep)

    assert sleeps == [3.0]
    assert len(result) == 2


async def test_provider_error_on_the_first_request_returns_its_message(sleep):
    outcome, _ = await _outcome([LlmProviderError("boom")], sleep)

    assert outcome == EvaluationOutcome(ratings=[], error="Provider error: boom", rate_limited=False)


async def test_uses_only_evaluation_profile_for_attempts_and_waits(sleep, sleeps):
    settings = SettingsFactory.build(
        extraction_llm_validation_retries=5,
        evaluation_llm_validation_retries=1,
        extraction_llm_retry_wait_seconds=9,
        evaluation_llm_retry_wait_seconds=4,
    )
    client = FakeLlmClient([LlmRateLimitError(None), "bad", "bad", "bad"])

    outcome = await evaluate_resume(client, REQUIREMENTS, RESUME, settings, sleep)

    assert (outcome.error, outcome.rate_limited) == (FAILED_MESSAGE, False)
    assert len(client.requests) == 3
    assert sleeps == [4]
