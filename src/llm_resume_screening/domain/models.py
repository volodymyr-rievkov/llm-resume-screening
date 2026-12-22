"""Domain enums and entities; see specs/resume-screening-prototype/SPEC.md section 4."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Category(StrEnum):
    CRITICAL = "critical"
    MUST_HAVE = "must_have"
    NICE_TO_HAVE = "nice_to_have"


class RequirementSource(StrEnum):
    LLM = "llm"
    RECRUITER = "recruiter"


class ResumeStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class Group(StrEnum):
    ALL_CRITICAL_MET = "all_critical_met"
    CRITICAL_PARTLY_MET = "critical_partly_met"
    CRITICAL_NOT_FOUND = "critical_not_found"


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class Session(FrozenModel):
    id: str
    created_at: datetime
    last_activity_at: datetime
    vacancy_text: str | None
    requirements_approved: bool


class Requirement(FrozenModel):
    id: int
    session_id: str
    position: int
    category: Category
    text: str
    quote: str | None
    quote_confirmed: bool | None
    source: RequirementSource
    included: bool


class Resume(FrozenModel):
    id: int
    session_id: str
    position: int
    filename: str
    text: str
    text_hash: str
    status: ResumeStatus
    error: str | None
    model: str | None
    created_at: datetime


class Rating(FrozenModel):
    resume_id: int
    requirement_id: int
    rating: Literal[0, 1, 2]
    explanation: str
    quote: str | None
    evidence_confirmed: bool


class RatingDraft(FrozenModel):
    requirement_id: int
    rating: Literal[0, 1, 2]
    explanation: str
    quote: str | None
    evidence_confirmed: bool
