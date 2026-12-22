from collections.abc import Iterator
from typing import Any

import pytest
from pydantic import ValidationError

from llm_resume_screening.llm.schemas import (
    ExtractionResponse,
    RatingsResponse,
    RepairResponse,
    ratings_schema,
    repair_schema,
    requirements_schema,
)

IDS = ["R1", "R2", "R3"]


def _object(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False, "required": required, "properties": properties}


def _wrap(key: str, item: dict[str, Any]) -> dict[str, Any]:
    return _object({key: {"type": "array", "items": item}}, [key])


EXPECTED_REQUIREMENTS = _wrap(
    "requirements",
    _object(
        {
            "category": {"type": "string", "enum": ["critical", "must_have", "nice_to_have"]},
            "text": {"type": "string"},
            "quote": {"type": "string"},
        },
        ["category", "text", "quote"],
    ),
)
EXPECTED_REPAIR = _wrap(
    "fixes",
    _object(
        {
            "requirement_id": {"type": "string", "enum": IDS},
            "text": {"type": "string"},
            "quote": {"type": "string"},
        },
        ["requirement_id", "text", "quote"],
    ),
)
EXPECTED_RATINGS = _wrap(
    "ratings",
    _object(
        {
            "requirement_id": {"type": "string", "enum": IDS},
            "rating": {"type": "integer", "enum": [0, 1, 2]},
            "explanation": {"type": "string"},
            "quote": {"type": ["string", "null"]},
        },
        ["requirement_id", "rating", "explanation", "quote"],
    ),
)

SCHEMAS = [
    (requirements_schema(), EXPECTED_REQUIREMENTS),
    (repair_schema(IDS), EXPECTED_REPAIR),
    (ratings_schema(IDS), EXPECTED_RATINGS),
]


def _objects(node: Any) -> Iterator[dict[str, Any]]:
    children = node.values() if isinstance(node, dict) else node if isinstance(node, list) else []
    if isinstance(node, dict) and node.get("type") == "object":
        yield node
    for child in children:
        yield from _objects(child)


@pytest.mark.parametrize(("schema", "expected"), SCHEMAS)
def test_schema_equals_spec(schema, expected):
    assert schema == expected


@pytest.mark.parametrize(("schema", "_"), SCHEMAS)
def test_every_object_is_strict(schema, _):
    objects = list(_objects(schema))

    assert len(objects) == 2
    for node in objects:
        assert node["additionalProperties"] is False
        assert sorted(node["required"]) == sorted(node["properties"])


@pytest.mark.parametrize("build", [repair_schema, ratings_schema])
def test_id_enum_keeps_given_ids_in_order(build):
    schema = build(["R3", "R1"])

    item = next(iter(schema["properties"].values()))["items"]
    assert item["properties"]["requirement_id"]["enum"] == ["R3", "R1"]


@pytest.mark.parametrize("build", [repair_schema, ratings_schema])
def test_id_enum_accepts_any_sequence(build):
    schema = build(("R2",))

    item = next(iter(schema["properties"].values()))["items"]
    assert item["properties"]["requirement_id"]["enum"] == ["R2"]


def test_schema_functions_return_fresh_dicts():
    assert requirements_schema() is not requirements_schema()


def test_extraction_response_parses_valid_json():
    parsed = ExtractionResponse.model_validate_json('{"requirements":[{"category":"critical","text":"t","quote":"q"}]}')

    assert parsed.requirements[0].category == "critical"
    assert parsed.requirements[0].quote == "q"


def test_repair_response_parses_valid_json():
    parsed = RepairResponse.model_validate_json('{"fixes":[{"requirement_id":"R1","text":"t","quote":"q"}]}')

    assert parsed.fixes[0].requirement_id == "R1"


@pytest.mark.parametrize("quote", ['"q"', "null"])
def test_ratings_response_parses_valid_json(quote):
    raw = f'{{"ratings":[{{"requirement_id":"R1","rating":1,"explanation":"e","quote":{quote}}}]}}'

    parsed = RatingsResponse.model_validate_json(raw)

    assert parsed.ratings[0].rating == 1
    assert parsed.ratings[0].quote == ("q" if quote != "null" else None)


ITEM = '{"category":"critical","text":"t","quote":"q"}'
RATING = '{"requirement_id":"R1","rating":1,"explanation":"e","quote":null}'


@pytest.mark.parametrize(
    ("model", "raw"),
    [
        (ExtractionResponse, '{"requirements":[],"extra":1}'),
        (ExtractionResponse, '{"requirements":[{"category":"critical","text":"t","quote":"q","x":1}]}'),
        (ExtractionResponse, '{"requirements":[{"category":"urgent","text":"t","quote":"q"}]}'),
        (ExtractionResponse, '{"requirements":[{"category":"critical","text":"t"}]}'),
        (ExtractionResponse, "{}"),
        (RepairResponse, '{"fixes":[{"requirement_id":"R1","text":"t"}]}'),
        (RepairResponse, '{"fixes":[{"requirement_id":"R1","text":"t","quote":"q","x":1}]}'),
        (RatingsResponse, RATING.replace('"rating":1', '"rating":3').join(['{"ratings":[', "]}"])),
        (RatingsResponse, RATING.replace(',"quote":null', "").join(['{"ratings":[', "]}"])),
        (RatingsResponse, RATING.replace("}", ',"x":1}').join(['{"ratings":[', "]}"])),
    ],
)
def test_invalid_response_raises_validation_error(model, raw):
    with pytest.raises(ValidationError):
        model.model_validate_json(raw)
