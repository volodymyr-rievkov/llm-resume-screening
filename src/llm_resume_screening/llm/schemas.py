"""Strict JSON schemas and response models; see specs/resume-screening-prototype/SPEC.md section 7.2."""

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from llm_resume_screening.domain.models import Category


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


def _list_of(key: str, item: dict[str, Any]) -> dict[str, Any]:
    return _object({key: {"type": "array", "items": item}})


def requirements_schema() -> dict[str, Any]:
    return _list_of(
        "requirements",
        _object(
            {
                "category": {"type": "string", "enum": [category.value for category in Category]},
                "text": {"type": "string"},
                "quote": {"type": "string"},
            }
        ),
    )


def repair_schema(requirement_ids: Sequence[str]) -> dict[str, Any]:
    return _list_of(
        "fixes",
        _object(
            {
                "requirement_id": {"type": "string", "enum": list(requirement_ids)},
                "text": {"type": "string"},
                "quote": {"type": "string"},
            }
        ),
    )


def ratings_schema(requirement_ids: Sequence[str]) -> dict[str, Any]:
    return _list_of(
        "ratings",
        _object(
            {
                "requirement_id": {"type": "string", "enum": list(requirement_ids)},
                "rating": {"type": "integer", "enum": [0, 1, 2]},
                "explanation": {"type": "string"},
                "quote": {"type": ["string", "null"]},
            }
        ),
    )


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractedItem(_StrictModel):
    category: Category
    text: str
    quote: str


class ExtractionResponse(_StrictModel):
    requirements: list[ExtractedItem]


class RepairItem(_StrictModel):
    requirement_id: str
    text: str
    quote: str


class RepairResponse(_StrictModel):
    fixes: list[RepairItem]


class RatingItem(_StrictModel):
    requirement_id: str
    rating: Literal[0, 1, 2]
    explanation: str
    quote: str | None


class RatingsResponse(_StrictModel):
    ratings: list[RatingItem]
