import json
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import pytest

from llm_resume_screening.domain.models import Category
from llm_resume_screening.domain.rules import CATEGORY_LIMITS, allowed_chars
from llm_resume_screening.llm.client import LlmError, LlmProviderError, LlmRateLimitError
from llm_resume_screening.services.requirements_extractor import (
    ExtractedRequirement,
    ExtractionFailedError,
    extract_requirements,
)
from tests.shared.constants import EXTRACTION_FAILED_MESSAGE
from tests.shared.factories.settings import SettingsFactory
from tests.shared.fake_llm import FakeLlmClient
from tests.shared.llm_responses import extraction_json, repair_json, schema_ids

VACANCY = "We need Python and Django experience. Docker is a plus. Kubernetes is nice."
CRITICAL = Category.CRITICAL.value
MUST_HAVE = Category.MUST_HAVE.value
NICE = Category.NICE_TO_HAVE.value
GOOD = (CRITICAL, "Python experience", "Python and Django experience")
GOOD_TWO = (NICE, "Docker", "Docker is a plus")
BAD_QUOTE = (MUST_HAVE, "Kubernetes", "Kubernetes is required")
NOT_FOUND_REASON = "quote is not an exact substring of the vacancy"


async def _run(
    responses: Sequence[str | LlmError],
    sleep: Callable[[float], Awaitable[None]],
    vacancy: str = VACANCY,
    **settings: Any,
) -> tuple[list[ExtractedRequirement], FakeLlmClient]:
    client = FakeLlmClient(responses)
    result = await extract_requirements(client, vacancy, SettingsFactory.build(**settings), sleep)
    return result, client


async def test_all_valid_one_call_flattens_in_category_order(sleep):
    result, client = await _run([extraction_json(GOOD_TWO, GOOD)], sleep)

    assert len(client.requests) == 1
    assert result == [
        ExtractedRequirement(
            category=Category.CRITICAL,
            text="Python experience",
            quote="Python and Django experience",
            quote_confirmed=True,
        ),
        ExtractedRequirement(
            category=Category.NICE_TO_HAVE, text="Docker", quote="Docker is a plus", quote_confirmed=True
        ),
    ]


async def test_all_three_arrays_flatten_critical_must_have_nice_with_matching_ids(sleep):
    must_a = (MUST_HAVE, "Django", "Django experience")
    must_b = (MUST_HAVE, "Kubernetes", "Kubernetes is required")
    result, client = await _run(
        [
            extraction_json(GOOD_TWO, must_a, GOOD, must_b),
            repair_json(("R3", "Kubernetes", "Kubernetes is nice")),
        ],
        sleep,
    )

    assert [(r.category, r.text) for r in result] == [
        (Category.CRITICAL, "Python experience"),
        (Category.MUST_HAVE, "Django"),
        (Category.MUST_HAVE, "Kubernetes"),
        (Category.NICE_TO_HAVE, "Docker"),
    ]
    assert schema_ids(client.requests[1].schema, "fixes") == ["R3"]
    assert '"id":"R3","category":"must_have"' in client.requests[1].user


@pytest.mark.parametrize("category", [CRITICAL, MUST_HAVE, NICE])
async def test_an_empty_array_is_fine(sleep, category):
    other = [c for c in (CRITICAL, MUST_HAVE, NICE) if c != category]
    items = [(c, f"text {c}", "Python") for c in other]
    result, _ = await _run([extraction_json(*items)], sleep)

    assert [r.category.value for r in result] == other


async def test_more_items_than_category_limits_are_all_returned(sleep):
    items = [(CRITICAL, f"text {n}", "Python") for n in range(CATEGORY_LIMITS[Category.CRITICAL] + 3)]
    result, _ = await _run([extraction_json(*items)], sleep)

    assert len(result) == len(items)


@pytest.mark.parametrize("retries", [0, 1, 2])
async def test_zero_items_on_every_attempt_fails(sleep, retries):
    client = FakeLlmClient([extraction_json()] * 5)
    settings = SettingsFactory.build(extraction_llm_validation_retries=retries)

    with pytest.raises(ExtractionFailedError) as raised:
        await extract_requirements(client, VACANCY, settings, sleep)

    assert str(raised.value) == EXTRACTION_FAILED_MESSAGE
    assert len(client.requests) == 1 + retries


@pytest.mark.parametrize("retries", [0, 2])
async def test_no_item_with_text_after_the_attempts_fails(sleep, retries):
    client = FakeLlmClient([extraction_json((CRITICAL, "  ", "Python")), *["bad"] * retries])
    settings = SettingsFactory.build(extraction_llm_validation_retries=retries)

    with pytest.raises(ExtractionFailedError) as raised:
        await extract_requirements(client, VACANCY, settings, sleep)

    assert str(raised.value) == EXTRACTION_FAILED_MESSAGE
    assert len(client.requests) == 1 + retries


async def test_text_and_quote_are_stripped(sleep):
    result, _ = await _run([extraction_json((CRITICAL, "  Python  ", "  Python and Django  "))], sleep)

    assert (result[0].text, result[0].quote, result[0].quote_confirmed) == ("Python", "Python and Django", True)


@pytest.mark.parametrize("invalid", ["not json", json.dumps({"critical": [{"quote": "q"}]}), "{}", extraction_json()])
async def test_invalid_json_then_valid_takes_two_calls(sleep, invalid):
    result, client = await _run([invalid, extraction_json(GOOD)], sleep)

    assert len(client.requests) == 2
    assert len(result) == 1


@pytest.mark.parametrize("retries", [0, 1, 2])
async def test_invalid_on_every_attempt_fails_after_all_attempts(sleep, retries):
    client = FakeLlmClient(["bad"] * 5)
    settings = SettingsFactory.build(extraction_llm_validation_retries=retries)

    with pytest.raises(ExtractionFailedError) as raised:
        await extract_requirements(client, VACANCY, settings, sleep)

    assert str(raised.value) == EXTRACTION_FAILED_MESSAGE
    assert len(client.requests) == 1 + retries


async def test_quote_not_found_repairs_only_that_item(sleep):
    result, client = await _run(
        [
            extraction_json(GOOD, BAD_QUOTE, GOOD_TWO),
            repair_json(("R2", "Kubernetes", "Kubernetes is nice")),
        ],
        sleep,
    )

    repair = client.requests[1]
    assert (schema_ids(repair.schema, "fixes")) == ["R2"]
    payload = json.loads(repair.user.split("Problems:\n")[1].split("\n\n<vacancy>")[0])
    assert [(p["id"], p["category"], p["problems"]) for p in payload] == [("R2", MUST_HAVE, [NOT_FOUND_REASON])]
    assert len(client.requests) == 2
    assert [r.quote_confirmed for r in result] == [True, True, True]
    assert result[1].quote == "Kubernetes is nice"


@pytest.mark.parametrize("retries", [1, 2])
async def test_quote_never_fixed_is_kept_unconfirmed(sleep, retries):
    result, client = await _run(
        [extraction_json(GOOD, BAD_QUOTE), *["not json"] * retries], sleep, extraction_llm_validation_retries=retries
    )

    assert len(client.requests) == 1 + retries
    assert [r.quote_confirmed for r in result] == [True, False]
    assert result[1].quote == "Kubernetes is required"


async def test_no_retries_means_no_repair(sleep):
    result, client = await _run([extraction_json(BAD_QUOTE)], sleep, extraction_llm_validation_retries=0)

    assert len(client.requests) == 1
    assert result[0].quote_confirmed is False


async def test_blank_quote_never_fixed_becomes_none_and_unconfirmed(sleep):
    result, _ = await _run([extraction_json((CRITICAL, "Python", " ")), "bad", "bad"], sleep)

    assert (result[0].quote, result[0].quote_confirmed) == (None, False)


async def test_blank_quote_fixed_by_repair_is_confirmed_with_fixed_quote(sleep):
    result, client = await _run(
        [extraction_json((CRITICAL, "Python", " ")), repair_json(("R1", "Python", "Python and Django"))], sleep
    )

    assert len(client.requests) == 2
    assert (result[0].quote, result[0].quote_confirmed) == ("Python and Django", True)


async def test_attempts_are_shared_with_extraction(sleep):
    result, client = await _run(["bad", extraction_json(BAD_QUOTE)], sleep, extraction_llm_validation_retries=1)

    assert len(client.requests) == 2
    assert result[0].quote_confirmed is False


async def test_quote_too_long_reported_without_not_found(sleep):
    long_quote = "q" * 200
    result, client = await _run(
        [extraction_json((CRITICAL, "Python", long_quote)), repair_json(("R1", "Python", "Python and Django"))], sleep
    )

    user = client.requests[1].user
    assert "quote is longer than 150 characters" in user
    assert NOT_FOUND_REASON not in user
    assert result[0].quote_confirmed is True


@pytest.mark.parametrize("in_vacancy", [True, False])
async def test_quote_too_long_never_fixed_is_confirmed_only_when_it_is_in_the_vacancy(sleep, in_vacancy):
    long_quote = "q" * 200
    vacancy = f"Need {long_quote} here" if in_vacancy else VACANCY

    result, client = await _run(
        [extraction_json((CRITICAL, "Python", long_quote)), "bad", "bad"], sleep, vacancy=vacancy
    )

    assert len(client.requests) == 3
    assert (result[0].quote, result[0].quote_confirmed) == (long_quote, in_vacancy)


async def test_text_too_long_never_fixed_is_kept_uncut(sleep):
    long_text = "t" * 300
    result, _ = await _run([extraction_json((CRITICAL, long_text, "Python")), "bad", "bad"], sleep)

    assert (result[0].text, result[0].quote_confirmed) == (long_text, True)


async def test_empty_text_never_fixed_is_dropped(sleep):
    result, _ = await _run([extraction_json((CRITICAL, "  ", "Python"), GOOD), "bad", "bad"], sleep)

    assert [r.text for r in result] == ["Python experience"]


@pytest.mark.parametrize("tolerance", [0, 5, 20])
async def test_length_boundary_accepted_without_repair(sleep, tolerance):
    settings = SettingsFactory.build(length_tolerance_percent=tolerance)
    text = "t" * allowed_chars(settings.max_requirement_chars, tolerance)
    quote = "q" * allowed_chars(settings.max_quote_chars, tolerance)
    result, client = await _run(
        [extraction_json((CRITICAL, text, quote))],
        sleep,
        vacancy=f"Need {quote} here",
        length_tolerance_percent=tolerance,
    )

    assert len(client.requests) == 1
    assert (result[0].text, result[0].quote, result[0].quote_confirmed) == (text, quote, True)


@pytest.mark.parametrize(
    ("tolerance", "over_text", "over_quote", "reason"),
    [
        (5, True, False, "text is empty or longer than 100 characters"),
        (0, True, False, "text is empty or longer than 100 characters"),
        (5, False, True, "quote is longer than 150 characters"),
        (0, False, True, "quote is longer than 150 characters"),
    ],
)
async def test_one_char_over_boundary_is_repaired(sleep, tolerance, over_text, over_quote, reason):
    settings = SettingsFactory.build(length_tolerance_percent=tolerance)
    text_limit = allowed_chars(settings.max_requirement_chars, tolerance)
    quote_limit = allowed_chars(settings.max_quote_chars, tolerance)
    text = "t" * (text_limit + (1 if over_text else 0))
    quote = "q" * (quote_limit + (1 if over_quote else 0))
    result, client = await _run(
        [extraction_json((CRITICAL, text, quote)), repair_json(("R1", "ok", "Python"))],
        sleep,
        vacancy=f"Need {quote} Python",
        length_tolerance_percent=tolerance,
    )

    assert len(client.requests) == 2
    assert reason in client.requests[1].user
    assert (result[0].text, result[0].quote) == ("ok", "Python")


async def test_several_problems_on_one_item_all_reported(sleep):
    _, client = await _run(
        [extraction_json((CRITICAL, "", "nowhere to be found")), repair_json(("R1", "Python", "Python"))], sleep
    )

    user = client.requests[1].user
    assert "text is empty or longer than 100 characters" in user
    assert NOT_FOUND_REASON in user


async def test_invalid_repair_response_consumes_attempt_and_changes_nothing(sleep):
    result, client = await _run([extraction_json(BAD_QUOTE), "bad"], sleep, extraction_llm_validation_retries=1)

    assert len(client.requests) == 2
    assert (result[0].quote, result[0].quote_confirmed) == ("Kubernetes is required", False)


async def test_repair_retried_after_invalid_repair_response(sleep):
    result, client = await _run(
        [extraction_json(BAD_QUOTE), "bad", repair_json(("R1", "Kubernetes", "Kubernetes is nice"))], sleep
    )

    assert len(client.requests) == 3
    assert result[0].quote_confirmed is True


async def test_duplicate_and_unknown_ids_ignored_and_missing_fix_keeps_problems(sleep):
    other_bad = (NICE, "Terraform", "Terraform is needed")
    result, client = await _run(
        [
            extraction_json(GOOD, BAD_QUOTE, other_bad),
            repair_json(
                ("R9", "Ignored", "Python"),
                ("R2", "Kubernetes", "Kubernetes is nice"),
                ("R2", "Duplicate", "Python"),
            ),
            repair_json(("R3", "Terraform", "Python")),
        ],
        sleep,
    )

    assert (schema_ids(client.requests[1].schema, "fixes")) == ["R2", "R3"]
    assert (schema_ids(client.requests[2].schema, "fixes")) == ["R3"]
    assert [(r.text, r.quote, r.quote_confirmed) for r in result[1:]] == [
        ("Kubernetes", "Kubernetes is nice", True),
        ("Terraform", "Python", True),
    ]


async def test_fix_keeps_original_category(sleep):
    result, _ = await _run([extraction_json(BAD_QUOTE), repair_json(("R1", "Kubernetes", "Kubernetes is nice"))], sleep)

    assert result[0].category is Category.MUST_HAVE


REQUEST_ERRORS = [
    pytest.param(LlmRateLimitError(3600), id="rate_limit"),
    pytest.param(LlmProviderError("boom"), id="provider_error"),
]


@pytest.mark.parametrize("error", REQUEST_ERRORS)
async def test_error_on_the_extraction_request_propagates(sleep, error):
    with pytest.raises(type(error)):
        await _run([error], sleep)


@pytest.mark.parametrize("error", REQUEST_ERRORS)
async def test_repair_error_keeps_the_extracted_items(sleep, error):
    result, client = await _run([extraction_json(GOOD, BAD_QUOTE), error], sleep)

    assert len(client.requests) == 2
    assert [(r.text, r.quote_confirmed) for r in result] == [("Python experience", True), ("Kubernetes", False)]


@pytest.mark.parametrize("error", REQUEST_ERRORS)
async def test_fix_from_an_earlier_repair_survives_a_later_repair_error(sleep, error):
    other_bad = (NICE, "Terraform", "Terraform is needed")
    result, client = await _run(
        [extraction_json(BAD_QUOTE, other_bad), repair_json(("R1", "Kubernetes", "Kubernetes is nice")), error], sleep
    )

    assert len(client.requests) == 3
    assert [(r.quote, r.quote_confirmed) for r in result] == [
        ("Kubernetes is nice", True),
        ("Terraform is needed", False),
    ]


@pytest.mark.parametrize("error", REQUEST_ERRORS)
async def test_repair_error_with_no_item_with_text_fails(sleep, error):
    with pytest.raises(ExtractionFailedError) as raised:
        await _run([extraction_json((CRITICAL, "  ", "Python")), error], sleep)

    assert str(raised.value) == EXTRACTION_FAILED_MESSAGE


@pytest.mark.parametrize("empty", ["", "   "])
async def test_fix_with_an_empty_text_is_ignored(sleep, empty):
    result, client = await _run(
        [extraction_json(BAD_QUOTE), repair_json(("R1", empty, "Kubernetes is nice")), "bad"], sleep
    )

    assert len(client.requests) == 3
    assert [(r.text, r.quote, r.quote_confirmed) for r in result] == [("Kubernetes", "Kubernetes is required", False)]


async def test_usable_fix_after_an_empty_one_for_the_same_id_is_applied(sleep):
    result, _ = await _run(
        [
            extraction_json(BAD_QUOTE),
            repair_json(("R1", " ", "Docker"), ("R1", "Kubernetes", "Kubernetes is nice")),
        ],
        sleep,
    )

    assert [(r.text, r.quote, r.quote_confirmed) for r in result] == [("Kubernetes", "Kubernetes is nice", True)]


async def test_rate_limit_waits_use_given_sleep(sleep, sleeps):
    result, _ = await _run([LlmRateLimitError(3), extraction_json(GOOD)], sleep)

    assert sleeps == [3]
    assert len(result) == 1


async def test_rate_limit_error_propagates_unchanged_with_its_message(sleep, sleeps):
    error = LlmRateLimitError(12.0)

    with pytest.raises(LlmRateLimitError, match=r"^Rate limit reached\. Try again in 12 s\.$") as raised:
        await _run([error], sleep)

    assert raised.value is error
    assert sleeps == []


async def test_uses_only_extraction_profile_for_attempts_and_waits(sleep, sleeps):
    settings = SettingsFactory.build(
        extraction_llm_validation_retries=1,
        evaluation_llm_validation_retries=5,
        extraction_llm_retry_wait_seconds=4,
        evaluation_llm_retry_wait_seconds=9,
    )
    client = FakeLlmClient([LlmRateLimitError(None), "bad", "bad", "bad"])

    with pytest.raises(ExtractionFailedError):
        await extract_requirements(client, VACANCY, settings, sleep)

    assert len(client.requests) == 3
    assert sleeps == [4]
