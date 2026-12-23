"""Request and response models; see specs/resume-screening-prototype/SPEC.md section 10."""

from pydantic import BaseModel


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


class VacancyCharsOut(BaseModel):
    char_count: int


class VacancyTextOut(BaseModel):
    text: str
