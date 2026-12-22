"""Builders for scripted LLM JSON responses; see SPEC section 13."""

import json
from collections.abc import Mapping
from typing import Any


def extraction_json(*items: tuple[str, str, str]) -> str:
    """Items are (category, text, quote)."""
    return json.dumps(
        {"requirements": [{"category": category, "text": text, "quote": quote} for category, text, quote in items]}
    )


def repair_json(*fixes: tuple[str, str, str]) -> str:
    """Fixes are (requirement_id, text, quote)."""
    return json.dumps({"fixes": [{"requirement_id": rid, "text": text, "quote": quote} for rid, text, quote in fixes]})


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
