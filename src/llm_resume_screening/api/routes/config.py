"""GET /config; see docs/specs/resume-screening-prototype/SPEC.md section 10."""

from typing import Annotated

from fastapi import APIRouter, Depends

from llm_resume_screening.api.dependencies import get_app_settings
from llm_resume_screening.api.schemas import ConfigOut
from llm_resume_screening.config import Settings

router = APIRouter(prefix="/config")


@router.get("")
async def get_config(settings: Annotated[Settings, Depends(get_app_settings)]) -> ConfigOut:
    return ConfigOut.from_settings(settings)
