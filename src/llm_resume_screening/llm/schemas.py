"""Strict JSON schemas and response models; see docs/specs/resume-screening-prototype/SPEC.md section 7.2."""

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from llm_resume_screening.domain.models import Category


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


def _list_of(key: str, item: dict[str, Any]) -> dict[str, Any]:
    return _object({key: {"type": "array", "items": item}})


def requirements_schema() -> dict[str, Any]:
    item = _object({"quote": {"type": "string"}, "text": {"type": "string"}})
    return _object({category.value: {"type": "array", "items": item} for category in Category})


def repair_schema(requirement_ids: Sequence[str]) -> dict[str, Any]:
    return _list_of(
        "fixes",
        _object(
            {
                "requirement_id": {"type": "string", "enum": list(requirement_ids)},
                "quote": {"type": "string"},
                "text": {"type": "string"},
            }
        ),
    )


def ratings_schema(requirement_ids: Sequence[str]) -> dict[str, Any]:
    return _list_of(
        "ratings",
        _object(
            {
                "requirement_id": {"type": "string", "enum": list(requirement_ids)},
                "quote": {"type": ["string", "null"]},
                "explanation": {"type": "string"},
                "rating": {"type": "integer", "enum": [0, 1, 2]},
            }
        ),
    )


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractedItem(_StrictModel):
    quote: str
    text: str


class ExtractionResponse(_StrictModel):
    critical: list[ExtractedItem]
    must_have: list[ExtractedItem]
    nice_to_have: list[ExtractedItem]


class RepairItem(_StrictModel):
    requirement_id: str
    quote: str
    text: str


class RepairResponse(_StrictModel):
    fixes: list[RepairItem]


class RatingItem(_StrictModel):
    requirement_id: str
    quote: str | None
    explanation: str
    rating: Literal[0, 1, 2]


class RatingsResponse(_StrictModel):
    ratings: list[RatingItem]
