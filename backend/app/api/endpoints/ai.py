from fastapi import APIRouter, Depends, HTTPException

from app.core.exceptions import (
    AIOutputValidationError,
    AIRateLimitError,
    AITimeoutError,
    InvalidAPIKeyError,
    ProviderUnavailableError,
)
from app.schemas.ai import ResumeFeedbackRequest, ResumeFeedbackResponse
from app.services.ai_service import AIService, ai_service

router = APIRouter(prefix="/ai", tags=["AI"])


def _get_ai_service() -> AIService:
    """Dependency that returns the module-level AIService singleton."""
    return ai_service


@router.post("/resume-feedback", response_model=ResumeFeedbackResponse)
async def resume_feedback(
    request: ResumeFeedbackRequest,
    service: AIService = Depends(_get_ai_service),
) -> ResumeFeedbackResponse:
    """
    Generate structured AI feedback for a resume based on structured ATS output.

    Accepts the full AnalysisResponse payload produced by POST /resume/analyze
    plus the original job description. Never re-runs the ATS engine internally.

    Returns a ResumeFeedbackResponse with six fields grounded in the ATS data:
    overall_assessment, strengths, weaknesses, missing_skills_explanation,
    ats_optimization, and action_plan.

    Error codes:
    - 422  Invalid request body (FastAPI validation; no AI call made).
    - 429  Provider rate limit exceeded.
    - 502  Provider returned a response that failed output validation.
    - 503  Provider unavailable or API key misconfiguration.
    - 504  Provider request timed out.
    """
    try:
        return await service.generate_resume_feedback(request)

    except AIRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    except AITimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc

    except AIOutputValidationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    except (InvalidAPIKeyError, ProviderUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
