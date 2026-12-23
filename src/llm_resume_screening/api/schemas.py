"""Request and response models; see specs/resume-screening-prototype/SPEC.md section 10."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel

from llm_resume_screening.domain.models import Category, RequirementSource, ResumeStatus
from llm_resume_screening.text.cleaning import replace_lone_surrogates

SafeText = Annotated[str, AfterValidator(replace_lone_surrogates)]


class ExtractOut(BaseModel):
    text: str
    char_count: int
    max_chars: int


class SessionCreatedOut(BaseModel):
    session_id: str


class SessionOut(BaseModel):
    session_id: str
    has_vacancy: bool
    requirements_approved: bool
    resume_count: int
    max_resumes: int


class VacancyIn(BaseModel):
    text: SafeText
    replace: bool = False


class VacancyOut(BaseModel):
    char_count: int
    changed: bool


class VacancyTextOut(BaseModel):
    text: str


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


class RequirementsOut(BaseModel):
    items: list[RequirementOut]
    limits: dict[Category, int]
    approved: bool


class ExtractRequest(BaseModel):
    replace: bool = False


class RequirementIn(BaseModel):
    category: Category
    text: SafeText


class RequirementPatch(BaseModel):
    text: SafeText | None = None
    category: Category | None = None
    included: bool | None = None


class ResumeIn(BaseModel):
    filename: SafeText
    text: SafeText


class ResumeOut(BaseModel):
    id: int
    filename: str
    char_count: int
    status: ResumeStatus
    error: str | None


class ResumeAddedOut(BaseModel):
    resume: ResumeOut
    duplicate: bool


class ResumeTextOut(BaseModel):
    text: str


class EvaluationStatusOut(BaseModel):
    running: bool
    pending: int
    processing: int
    done: int
    failed: int
