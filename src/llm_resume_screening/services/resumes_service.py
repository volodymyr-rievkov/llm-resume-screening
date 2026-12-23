"""Resumes service; see specs/resume-screening-prototype/SPEC.md section 8.3."""

import hashlib

from pydantic import BaseModel, ConfigDict

from llm_resume_screening.api.errors import AppError
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Resume, ResumeStatus, Session
from llm_resume_screening.storage.repository import NewResume, Repository
from llm_resume_screening.text.cleaning import clean_text, count_meaningful_chars


class AddResumeResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    resume: Resume
    duplicate: bool


def _check_length(text: str, settings: Settings) -> None:
    if count_meaningful_chars(text) < settings.min_text_chars:
        raise AppError(422, "text_too_short", "The resume text is empty or too short (scanned file?).")
    if len(text) > settings.max_text_chars:
        raise AppError(422, "text_too_long", f"The resume text exceeds {settings.max_text_chars} characters.")


async def add_resume(
    repo: Repository, session: Session, filename: str, text: str, settings: Settings
) -> AddResumeResult:
    if session.vacancy_text is None:
        raise AppError(409, "no_vacancy", "The session has no vacancy.")
    cleaned = clean_text(text)
    _check_length(cleaned, settings)
    text_hash = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
    existing = await repo.find_resume_by_hash(session.id, text_hash)
    if existing is not None:
        return AddResumeResult(resume=existing, duplicate=True)
    if await repo.count_resumes(session.id) >= settings.max_resumes_per_session:
        raise AppError(409, "resume_limit_reached", f"At most {settings.max_resumes_per_session} resumes per session.")
    item = NewResume(
        filename=filename, text=cleaned, text_hash=text_hash, status=ResumeStatus.PENDING, error=None, model=None
    )
    return AddResumeResult(resume=await repo.add_resume(session.id, item), duplicate=False)


async def _get_resume(repo: Repository, session: Session, resume_id: int) -> Resume:
    resume = await repo.get_resume(session.id, resume_id)
    if resume is None:
        raise AppError(404, "resume_not_found", "Resume not found.")
    return resume


async def delete_resume(repo: Repository, session: Session, resume_id: int) -> None:
    resume = await _get_resume(repo, session, resume_id)
    if resume.status is ResumeStatus.PROCESSING:
        raise AppError(409, "resume_processing", "The resume is being evaluated.")
    await repo.delete_resume(session.id, resume_id)


async def retry_resume(repo: Repository, session: Session, resume_id: int) -> Resume:
    resume = await _get_resume(repo, session, resume_id)
    if resume.status is not ResumeStatus.FAILED:
        raise AppError(409, "invalid_state", "Only failed resumes can be retried.")
    await repo.set_resume_status(resume_id, ResumeStatus.PENDING, None)
    return resume.model_copy(update={"status": ResumeStatus.PENDING, "error": None, "model": None})
