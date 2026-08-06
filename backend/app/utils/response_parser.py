import json
from typing import Any

from pydantic import ValidationError

from app.core.exceptions import AIOutputValidationError
from app.schemas.ai import CoverLetterResponse, ResumeFeedbackResponse, ResumeTailorResponse


class ResponseParser:
    """Parses provider text into validated, provider-independent AI response models."""

    @staticmethod
    def parse_resume_feedback(content: str) -> ResumeFeedbackResponse:
        """Parse and validate a ResumeFeedbackResponse JSON object from provider text."""
        if not content or not content.strip():
            raise AIOutputValidationError("Resume feedback response is empty.")

        try:
            payload: Any = json.loads(content)
        except json.JSONDecodeError as exc:
            raise AIOutputValidationError(
                f"Resume feedback response is not valid JSON: {exc.msg}."
            ) from exc

        if not isinstance(payload, dict):
            raise AIOutputValidationError(
                "Resume feedback response must be a JSON object."
            )

        try:
            return ResumeFeedbackResponse.model_validate(payload)
        except ValidationError as exc:
            errors = exc.errors(include_url=False)
            raise AIOutputValidationError(
                f"Resume feedback response failed schema validation: {errors}"
            ) from exc

    @staticmethod
    def parse_resume_tailor(content: str) -> ResumeTailorResponse:
        """Parse and validate a ResumeTailorResponse JSON object from provider text."""
        if not content or not content.strip():
            raise AIOutputValidationError("Resume tailor response is empty.")

        try:
            payload: Any = json.loads(content)
        except json.JSONDecodeError as exc:
            raise AIOutputValidationError(
                f"Resume tailor response is not valid JSON: {exc.msg}."
            ) from exc

        if not isinstance(payload, dict):
            raise AIOutputValidationError(
                "Resume tailor response must be a JSON object."
            )

        try:
            return ResumeTailorResponse.model_validate(payload)
        except ValidationError as exc:
            errors = exc.errors(include_url=False)
            raise AIOutputValidationError(
                f"Resume tailor response failed schema validation: {errors}"
            ) from exc

    @staticmethod
    def parse_cover_letter(content: str) -> CoverLetterResponse:
        """Parse and validate a CoverLetterResponse JSON object from provider text."""
        if not content or not content.strip():
            raise AIOutputValidationError("Cover letter response is empty.")

        try:
            payload: Any = json.loads(content)
        except json.JSONDecodeError as exc:
            raise AIOutputValidationError(
                f"Cover letter response is not valid JSON: {exc.msg}."
            ) from exc

        if not isinstance(payload, dict):
            raise AIOutputValidationError(
                "Cover letter response must be a JSON object."
            )

        try:
            response_model = CoverLetterResponse.model_validate(payload)
        except ValidationError as exc:
            errors = exc.errors(include_url=False)
            raise AIOutputValidationError(
                f"Cover letter response failed schema validation: {errors}"
            ) from exc

        if len(response_model.paragraphs) == 0:
            raise AIOutputValidationError(
                "Cover letter response must contain at least one paragraph."
            )

        sections = [p.section for p in response_model.paragraphs]
        if len(sections) != len(set(sections)):
            raise AIOutputValidationError(
                "Cover letter response contains duplicate section types."
            )

        return response_model
