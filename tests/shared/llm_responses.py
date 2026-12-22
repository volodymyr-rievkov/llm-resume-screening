"""Builders for scripted LLM JSON responses; see SPEC section 13."""

import json
from collections.abc import Mapping
from typing import Any

from llm_resume_screening.domain.models import Category


def extraction_json(*items: tuple[str, str, str]) -> str:
    """Items are (category, text, quote); the output groups them by category, keeping the given order."""
    grouped = {
        category.value: [
            {"quote": quote, "text": text} for item_category, text, quote in items if item_category == category.value
        ]
        for category in Category
    }
    return json.dumps(grouped)


def repair_json(*fixes: tuple[str, str, str]) -> str:
    """Fixes are (requirement_id, text, quote)."""
    return json.dumps({"fixes": [{"requirement_id": rid, "quote": quote, "text": text} for rid, text, quote in fixes]})


def schema_ids(schema: Mapping[str, Any], key: str) -> list[str]:
    ids: list[str] = schema["properties"][key]["items"]["properties"]["requirement_id"]["enum"]
    return ids


def ratings_json(*ratings: tuple[str, int, str, str | None]) -> str:
    """Ratings are (requirement_id, rating, explanation, quote)."""
    return json.dumps(
        {
            "ratings": [
                {"requirement_id": rid, "rating": rating, "explanation": explanation, "quote": quote}
                for rid, rating, explanation, quote in ratings
            ]
        }
    )
