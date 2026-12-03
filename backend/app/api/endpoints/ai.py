from fastapi import APIRouter, Depends, HTTPException, Response
from app.api.validation import PrivateInputRoute

from app.core.exceptions import (
    AIEvidenceDisabledError,
    AIEvidenceModelUnsupportedError,
    AIEvidenceRequiredError,
    AIInputBudgetExceededError,
    AIOutputValidationError,
    AIRateLimitError,
    AITimeoutError,
    InvalidAIResponseError,
    InvalidAPIKeyError,
    ProviderUnavailableError,
)
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from app.schemas.ai import (
    CoverLetterRequest,
    CoverLetterResponse,
    ResumeFeedbackRequest,
    ResumeFeedbackResponse,
    ResumeTailorRequest,
    ResumeTailorResponse,
)
from app.services.ai_service import AIService, ai_service

router = APIRouter(
    prefix="/ai",
    tags=["AI"],
    route_class=PrivateInputRoute,
    responses={
        409: {"description": "Resume evidence rollout is disabled."},
        413: {"description": "Submitted evidence or model input exceeds its budget."},
        503: {"description": "AI provider or evidence-aware model configuration is unavailable."},
    },
)


def _get_ai_service() -> AIService:
    """Dependency that returns the module-level AIService singleton."""
    return ai_service


@asynccontextmanager
async def _handle_ai_exceptions() -> AsyncGenerator[None, None]:
    """Context manager to map AI domain exceptions to HTTP error status codes."""
    try:
        yield
    except AIEvidenceDisabledError:
        raise HTTPException(status_code=409, detail="Resume evidence generation is disabled.") from None
    except AIEvidenceRequiredError:
        raise HTTPException(status_code=422, detail=[{
            "loc": ["body", "resume_evidence"],
            "type": "missing",
            "msg": "This operation requires resume evidence.",
        }]) from None
    except AIInputBudgetExceededError:
        raise HTTPException(status_code=413, detail="AI input exceeds the supported budget.") from None
    except AIEvidenceModelUnsupportedError:
        raise HTTPException(
            status_code=503, detail="Resume evidence generation is unavailable for the configured model."
        ) from None
    except AIRateLimitError:
        raise HTTPException(status_code=429, detail="AI provider rate limit exceeded.") from None
    except AITimeoutError:
        raise HTTPException(status_code=504, detail="AI provider request timed out.") from None
    except (AIOutputValidationError, InvalidAIResponseError):
        raise HTTPException(status_code=502, detail="AI provider returned an invalid response.") from None
    except (InvalidAPIKeyError, ProviderUnavailableError):
        raise HTTPException(status_code=503, detail="AI provider is unavailable.") from None


@router.post("/resume-feedback", response_model=ResumeFeedbackResponse)
async def resume_feedback(
    request: ResumeFeedbackRequest,
    response: Response,
    service: AIService = Depends(_get_ai_service),
) -> ResumeFeedbackResponse:
    """
    Generate structured AI feedback for a resume based on structured ATS output.

    Accepts ATS results and the original job description. With rollout enabled,
    optional top-level resume evidence supports cited wording observations.
    The ATS engine is never re-run.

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
    async with _handle_ai_exceptions():
        response.headers["Cache-Control"] = "no-store"
        return await service.generate_resume_feedback(request)


@router.post("/tailor", response_model=ResumeTailorResponse)
async def tailor_resume(
    request: ResumeTailorRequest,
    response: Response,
    service: AIService = Depends(_get_ai_service),
) -> ResumeTailorResponse:
    """
    Generate section-by-section resume tailoring suggestions.

    Rollout-enabled requests require top-level resume evidence. Legacy ATS-only
    suggestions are not evidence-verified. The ATS engine is never re-run.

    Returns a ResumeTailorResponse containing:
    - tailoring_strategy: High-level overview of tailoring recommendations
    - suggestions: List of TailoringSuggestion objects (section, original, suggested, reason)

    Error codes:
    - 422  Invalid request body (FastAPI validation; no AI call made).
    - 429  Provider rate limit exceeded.
    - 502  Provider returned a response that failed output validation.
    - 503  Provider unavailable or API key misconfiguration.
    - 504  Provider request timed out.
    """
    async with _handle_ai_exceptions():
        response.headers["Cache-Control"] = "no-store"
        return await service.tailor_resume(request)


@router.post("/cover-letter", response_model=CoverLetterResponse)
async def generate_cover_letter(
    request: CoverLetterRequest,
    response: Response,
    service: AIService = Depends(_get_ai_service),
) -> CoverLetterResponse:
    """
    Generate a targeted, structured cover letter.

    Rollout-enabled requests require top-level resume evidence. Legacy ATS-only
    letters are not evidence-verified. The ATS engine is never re-run.

    Returns a CoverLetterResponse containing structured paragraphs with evidence mappings.

    Error codes:
    - 422  Invalid request body (FastAPI validation; no AI call made).
    - 429  Provider rate limit exceeded.
    - 502  Provider returned a response that failed output validation.
    - 503  Provider unavailable or API key misconfiguration.
    - 504  Provider request timed out.
    """
    async with _handle_ai_exceptions():
        response.headers["Cache-Control"] = "no-store"
        return await service.generate_cover_letter(request)
