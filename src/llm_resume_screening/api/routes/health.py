"""GET /health; see docs/specs/dockerization/SPEC.md section 2."""

from fastapi import APIRouter

from llm_resume_screening.api.schemas import HealthOut

router = APIRouter(prefix="/health")


@router.get("")
async def get_health() -> HealthOut:
    return HealthOut(status="ok")
