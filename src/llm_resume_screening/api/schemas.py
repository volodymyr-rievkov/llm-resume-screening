"""Request and response models; see specs/resume-screening-prototype/SPEC.md section 10."""

from pydantic import BaseModel

from llm_resume_screening.domain.models import Category, RequirementSource, ResumeStatus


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
    text: str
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
    text: str


class RequirementPatch(BaseModel):
    text: str | None = None
    category: Category | None = None
    included: bool | None = None


class ResumeIn(BaseModel):
    filename: str
    text: str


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
