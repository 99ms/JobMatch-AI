import json
import logging
import time
import uuid
from typing import Any, Dict

from app.core.config import settings
from app.core.exceptions import (
    AIEvidenceDisabledError,
    AIEvidenceModelUnsupportedError,
    AIEvidenceRequiredError,
    AIException,
    AIInputBudgetExceededError,
)
from app.providers.base_provider import BaseAIProvider
from app.providers.provider_factory import ProviderFactory
from app.schemas.ai import (
    ResumeFeedbackRequest,
    ResumeFeedbackResponse,
    ResumeTailorRequest,
    ResumeTailorResponse,
    CoverLetterRequest,
    CoverLetterResponse,
    InterviewQuestionsRequest,
    InterviewQuestionsResponse,
    EvidenceAIRequest,
    ProviderRequest,
)
from app.utils.prompt_manager import PromptManager
from app.utils.response_parser import ResponseParser

logger = logging.getLogger(__name__)


def _log_operation(
    *,
    operation: str,
    provider: str,
    model: str,
    request_id: str,
    duration_ms: int,
    success: bool,
    error: str | None = None,
) -> None:
    """
    Emits a single structured log line for every AI operation.
    Fields are explicit and do not contain prompts, resume text, job descriptions,
    API keys, or any personally identifiable information.
    """
    log_record: Dict[str, Any] = {
        "event": "ai_operation",
        "operation": operation,
        "provider": provider,
        "model": model,
        "request_id": request_id,
        "duration_ms": duration_ms,
        "success": success,
    }
    if error:
        log_record["error"] = error

    if success:
        logger.info(log_record)
    else:
        logger.error(log_record)


class AIService:
    """
    Provider-agnostic AI service.

    Responsibilities:
      - Accept structured ATS request models as input.
      - Delegate prompt loading to PromptManager.
      - Delegate generation to an injected BaseAIProvider.
      - Emit structured operational logs.
      - Return provider-independent response models.

    This service is intentionally decoupled from the deterministic ATS engine.
    The engine produces structured JSON; this service consumes it.
    """

    def __init__(self, provider: BaseAIProvider | None = None) -> None:
        self._provider: BaseAIProvider = provider or ProviderFactory.get_provider()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _call_provider(self, operation: str, request: ProviderRequest) -> str:
        """
        Executes a prompt against the injected provider and returns raw content.
        Handles timing, logging, and exception normalisation.
        """
        request_id = str(uuid.uuid4())
        start = time.monotonic()
        success = True
        error_msg: str | None = None

        try:
            response = await self._provider.generate(request)
            return response.content
        except AIException as exc:
            success = False
            error_msg = type(exc).__name__
            raise
        finally:
            duration_ms = int((time.monotonic() - start) * 1000)
            _log_operation(
                operation=operation,
                provider=self._provider.__class__.__name__,
                model=getattr(self._provider, "model", "unknown"),
                request_id=request_id,
                duration_ms=duration_ms,
                success=success,
                error=error_msg,
            )

    def _prepare_generation(
        self, request: EvidenceAIRequest, prompt_name: str, *, evidence_required: bool
    ) -> ProviderRequest:
        evidence = request.resume_evidence
        if not settings.AI_EVIDENCE_ENABLED and evidence is not None:
            raise AIEvidenceDisabledError()
        if settings.AI_EVIDENCE_ENABLED and evidence_required and evidence is None:
            raise AIEvidenceRequiredError()

        data: dict[str, object] = {
            "ats_results": request.resume_stats.model_dump(mode="json"),
            "job_description": request.job_description,
        }
        if evidence is not None:
            evidence_data = evidence.model_dump(mode="json")
            evidence_json = json.dumps(evidence_data, separators=(",", ":"))
            if len(evidence_json.encode("utf-8")) > settings.AI_EVIDENCE_MAX_BYTES:
                raise AIInputBudgetExceededError()
            data["candidate_evidence"] = evidence_data

        generation = ProviderRequest(
            instructions=PromptManager.get_instructions(
                prompt_name, "v2" if evidence is not None else "v1"
            ),
            data=json.dumps(data),
        )
        if evidence is not None:
            fits = self._provider.evidence_input_fits(generation)
            if fits is None:
                raise AIEvidenceModelUnsupportedError()
            if not fits:
                raise AIInputBudgetExceededError()
        return generation

    async def generate_resume_feedback(
        self, request: ResumeFeedbackRequest
    ) -> ResumeFeedbackResponse:
        """
        Renders the feedback prompt with the structured ATS output, delegates generation,
        and returns a validated ResumeFeedbackResponse.
        """
        generation = self._prepare_generation(request, "resume_feedback", evidence_required=False)
        content = await self._call_provider("generate_resume_feedback", generation)
        return ResponseParser.parse_resume_feedback(
            content, evidence_aware=request.resume_evidence is not None
        )

    async def tailor_resume(
        self, request: ResumeTailorRequest
    ) -> ResumeTailorResponse:
        generation = self._prepare_generation(request, "tailor_resume", evidence_required=True)
        content = await self._call_provider("tailor_resume", generation)
        return ResponseParser.parse_resume_tailor(
            content, evidence_aware=request.resume_evidence is not None
        )

    async def generate_cover_letter(
        self, request: CoverLetterRequest
    ) -> CoverLetterResponse:
        generation = self._prepare_generation(request, "cover_letter", evidence_required=True)
        content = await self._call_provider("generate_cover_letter", generation)
        return ResponseParser.parse_cover_letter(
            content, evidence_aware=request.resume_evidence is not None
        )

    async def generate_interview_questions(
        self, request: InterviewQuestionsRequest
    ) -> InterviewQuestionsResponse:
        """Stub."""
        prompt = PromptManager.get_prompt("interview_questions", "v1")
        _ = await self._call_provider("generate_interview_questions", ProviderRequest(prompt, "{}"))
        return InterviewQuestionsResponse(questions=[])


# Module-level singleton, using the default provider from settings.
# Tests should instantiate AIService(provider=MockProvider()) directly.
ai_service = AIService()
