import json
from typing import Any

from pydantic import ValidationError

from app.core.exceptions import AIOutputValidationError
from app.schemas.ai import (
    CoverLetterResponse,
    CoverLetterSection,
    ResumeFeedbackResponse,
    ResumeTailorResponse,
)


class ResponseParser:
    """Parses provider text into validated, provider-independent AI response models."""

    @staticmethod
    def parse_resume_feedback(content: str, *, evidence_aware: bool = False) -> ResumeFeedbackResponse:
        """Parse and validate a ResumeFeedbackResponse JSON object from provider text."""
        if not content or not content.strip():
            raise AIOutputValidationError("Resume feedback response is empty.")

        try:
            payload: Any = json.loads(content)
        except json.JSONDecodeError as exc:
            raise AIOutputValidationError(
                f"Resume feedback response is not valid JSON at line {exc.lineno}, column {exc.colno}."
            ) from None

        if not isinstance(payload, dict):
            raise AIOutputValidationError(
                "Resume feedback response must be a JSON object."
            )

        try:
            response_model = ResumeFeedbackResponse.model_validate(payload)
        except ValidationError:
            raise AIOutputValidationError(
                "Resume feedback response failed schema validation."
            ) from None
        if not evidence_aware and response_model.wording_observations is not None:
            raise AIOutputValidationError("ATS-only feedback must omit wording observations.")
        return response_model

    @staticmethod
    def parse_resume_tailor(content: str, *, evidence_aware: bool = False) -> ResumeTailorResponse:
        """Parse and validate a ResumeTailorResponse JSON object from provider text."""
        if not content or not content.strip():
            raise AIOutputValidationError("Resume tailor response is empty.")

        try:
            payload: Any = json.loads(content)
        except json.JSONDecodeError as exc:
            raise AIOutputValidationError(
                f"Resume tailor response is not valid JSON at line {exc.lineno}, column {exc.colno}."
            ) from None

        if not isinstance(payload, dict):
            raise AIOutputValidationError(
                "Resume tailor response must be a JSON object."
            )

        try:
            response_model = ResumeTailorResponse.model_validate(payload)
        except ValidationError:
            raise AIOutputValidationError(
                "Resume tailor response failed schema validation."
            ) from None
        for suggestion in response_model.suggestions:
            if evidence_aware and (suggestion.evidence_id is None or not suggestion.original.strip()):
                raise AIOutputValidationError("Evidence-aware suggestions require a cited original passage.")
            if not evidence_aware and suggestion.evidence_id is not None:
                raise AIOutputValidationError("ATS-only tailoring must omit candidate citations.")
        return response_model

    @staticmethod
    def parse_cover_letter(content: str, *, evidence_aware: bool = False) -> CoverLetterResponse:
        """Parse and validate a CoverLetterResponse JSON object from provider text."""
        if not content or not content.strip():
            raise AIOutputValidationError("Cover letter response is empty.")

        try:
            payload: Any = json.loads(content)
        except json.JSONDecodeError as exc:
            raise AIOutputValidationError(
                f"Cover letter response is not valid JSON at line {exc.lineno}, column {exc.colno}."
            ) from None

        if not isinstance(payload, dict):
            raise AIOutputValidationError(
                "Cover letter response must be a JSON object."
            )

        try:
            response_model = CoverLetterResponse.model_validate(payload)
        except ValidationError:
            raise AIOutputValidationError(
                "Cover letter response failed schema validation."
            ) from None

        if len(response_model.paragraphs) == 0:
            raise AIOutputValidationError(
                "Cover letter response must contain at least one paragraph."
            )

        sections = [p.section for p in response_model.paragraphs]
        if len(sections) != len(set(sections)):
            raise AIOutputValidationError(
                "Cover letter response contains duplicate section types."
            )

        for paragraph in response_model.paragraphs:
            if not evidence_aware:
                if paragraph.candidate_evidence is not None:
                    raise AIOutputValidationError("ATS-only cover letters must omit candidate citations.")
                continue
            if paragraph.candidate_evidence is None:
                raise AIOutputValidationError("Evidence-aware paragraphs require a candidate citation list.")
            if paragraph.section in {
                CoverLetterSection.EXPERIENCE, CoverLetterSection.SKILLS, CoverLetterSection.MOTIVATION
            } and not paragraph.candidate_evidence:
                raise AIOutputValidationError("Candidate paragraphs require at least one citation.")
            if any(item.source not in {"ats_results", "job_description"} for item in paragraph.supporting_evidence):
                raise AIOutputValidationError("Cover letter context must identify ATS results or the job description.")

        return response_model
