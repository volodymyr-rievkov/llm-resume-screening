"""Request and response models; see specs/resume-screening-prototype/SPEC.md section 10."""

from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, StringConstraints

from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Category, Requirement, RequirementSource, Resume, ResumeStatus
from llm_resume_screening.domain.rules import (
    CATEGORY_LIMITS,
    CATEGORY_WEIGHTS,
    MAX_VACANCY_NAME_CHARS,
    allowed_chars,
)
from llm_resume_screening.text.cleaning import replace_lone_surrogates
from llm_resume_screening.text.extraction import SUPPORTED_EXTENSIONS
from llm_resume_screening.text.quotes import find_quote

SafeText = Annotated[str, AfterValidator(replace_lone_surrogates)]
VacancyName = Annotated[SafeText, StringConstraints(strip_whitespace=True, max_length=MAX_VACANCY_NAME_CHARS)]


class HealthOut(BaseModel):
    status: Literal["ok"]


class FileTextOut(BaseModel):
    text: str
    char_count: int


class SessionCreatedOut(BaseModel):
    session_id: str


class SessionOut(BaseModel):
    session_id: str
    has_vacancy: bool
    requirement_count: int
    resume_count: int
    extracting: bool
    extraction_failed: bool


class CategoryConfig(BaseModel):
    limit: int
    weight: float


class ConfigOut(BaseModel):
    file_extensions: list[str]
    max_file_bytes: int
    min_text_chars: int
    max_text_chars: int
    max_requirement_chars: int
    max_vacancy_name_chars: int
    max_resumes_per_session: int
    session_ttl_seconds: float
    categories: dict[Category, CategoryConfig]

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(
            file_extensions=sorted(SUPPORTED_EXTENSIONS),
            max_file_bytes=settings.max_file_bytes,
            min_text_chars=settings.min_text_chars,
            max_text_chars=settings.max_text_chars,
            max_requirement_chars=settings.max_requirement_chars,
            max_vacancy_name_chars=MAX_VACANCY_NAME_CHARS,
            max_resumes_per_session=settings.max_resumes_per_session,
            session_ttl_seconds=settings.session_ttl_hours * 3600,
            categories={
                category: CategoryConfig(limit=limit, weight=CATEGORY_WEIGHTS[category])
                for category, limit in CATEGORY_LIMITS.items()
            },
        )


class VacancyIn(BaseModel):
    name: VacancyName = ""
    text: SafeText
    replace: bool = False


class VacancyNameIn(BaseModel):
    name: VacancyName


class VacancyNameOut(BaseModel):
    name: str


class VacancyOut(BaseModel):
    name: str
    char_count: int
    changed: bool


class VacancyTextOut(BaseModel):
    name: str
    text: str


class QuotePlaceOut(BaseModel):
    """Where a quote is in its source text, in code points; `end` is exclusive."""

    start: int
    end: int


def _quote_place(requirement: Requirement, vacancy_text: str) -> QuotePlaceOut | None:
    if not (requirement.quote and requirement.quote_confirmed):
        return None
    place = find_quote(requirement.quote, vacancy_text)
    return QuotePlaceOut(start=place[0], end=place[1]) if place else None


class RequirementOut(BaseModel):
    id: int
    position: int
    category: Category
    text: str
    quote: str | None
    quote_confirmed: bool | None
    source: RequirementSource
    included: bool
    text_too_long: bool
    rated: bool  # every DONE resume has a rating for it
    quote_place: QuotePlaceOut | None

    @classmethod
    def from_domain(cls, requirement: Requirement, settings: Settings, vacancy_text: str, *, rated: bool) -> Self:
        limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
        return cls(
            **requirement.model_dump(exclude={"session_id"}),
            text_too_long=len(requirement.text) > limit,
            rated=rated,
            quote_place=_quote_place(requirement, vacancy_text),
        )


class RequirementsOut(BaseModel):
    items: list[RequirementOut]

    @classmethod
    def from_domain(
        cls, requirements: Sequence[Requirement], unrated_ids: AbstractSet[int], settings: Settings, vacancy_text: str
    ) -> Self:
        return cls(
            items=[
                RequirementOut.from_domain(r, settings, vacancy_text, rated=r.id not in unrated_ids)
                for r in requirements
            ]
        )


class ExtractRequest(BaseModel):
    replace: bool = False


class RequirementIn(BaseModel):
    category: Category
    text: SafeText


class RequirementPatch(BaseModel):
    text: SafeText


class ResumeIn(BaseModel):
    filename: SafeText
    text: SafeText
    shortened: bool = False


class ResumeOut(BaseModel):
    id: int
    filename: str
    char_count: int
    shortened: bool
    status: ResumeStatus
    error: str | None

    @classmethod
    def from_domain(cls, resume: Resume) -> Self:
        return cls(
            id=resume.id,
            filename=resume.filename,
            char_count=len(resume.text),
            shortened=resume.shortened,
            status=resume.status,
            error=resume.error,
        )


class ResumeAddedOut(BaseModel):
    resume: ResumeOut
    duplicate: bool


class ResumeTextOut(BaseModel):
    text: str


class QuoteLocationOut(QuotePlaceOut):
    requirement_id: int


class EvaluationStart(BaseModel):
    restart: bool = False


class EvaluationStatusOut(BaseModel):
    running: bool
    pending: int
    processing: int
    done: int
    failed: int
