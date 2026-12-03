import pytest
import asyncio
import json
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.exceptions import (
    AIException,
    ProviderUnavailableError,
    InvalidAPIKeyError,
    AITimeoutError,
    AIRateLimitError,
    InvalidAIResponseError,
    AIOutputValidationError,
)
from app.utils.prompt_manager import PromptManager
from app.utils.response_parser import ResponseParser
from app.utils.token_utils import estimate_tokens
from app.providers.base_provider import BaseAIProvider
from app.providers.provider_factory import ProviderFactory
from app.providers.openai_provider import OpenAIProvider
from app.schemas.ai import (
    ProviderRequest,
    ProviderResponse,
    TokenUsage,
    ResumeFeedbackRequest,
    ResumeFeedbackResponse,
    ResumeTailorRequest,
    CoverLetterRequest,
    InterviewQuestionsRequest,
)
from app.schemas.resume import AnalysisResponse, SkillCategory, Statistics, SectionMatch
from app.services.ai_service import AIService
from app.main import app


def make_openai_completion(
    content: str | None = "Generated response",
    prompt_tokens: int | None = 12,
    completion_tokens: int | None = 8,
) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        ),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_provider_response(content: str = "mock") -> ProviderResponse:
    return ProviderResponse(
        content=content,
        token_usage=TokenUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        provider="mock",
        model="mock-model",
        duration_ms=1,
    )

def make_analysis_response(**overrides) -> AnalysisResponse:
    """Builds a minimal valid AnalysisResponse for use in test fixtures."""
    defaults = dict(
        filename="cv.pdf",
        match_score=75.0,
        matching_keywords=["python"],
        missing_keywords=["docker"],
        matched_skills=[
            SkillCategory(
                category="languages",
                weight=3,
                matched_skills=["python"],
                missing_skills=[],
                points_earned=15.0,
                points_possible=15.0,
            )
        ],
        missing_skills=[
            SkillCategory(
                category="cloud",
                weight=2,
                matched_skills=[],
                missing_skills=["docker"],
                points_earned=0.0,
                points_possible=10.0,
            )
        ],
        statistics=Statistics(
            total_required_skills=2,
            total_matched_skills=1,
            total_missing_skills=1,
            coverage_percentage=50.0,
            total_points_earned=15.0,
            total_points_possible=25.0,
        ),
        sections=[SectionMatch(section_name="skills", matched_skills=["python"])],
    )
    defaults.update(overrides)
    return AnalysisResponse(**defaults)


def make_resume_feedback_json(**overrides) -> str:
    payload = {
        "overall_assessment": "The ATS analysis reports a strong match.",
        "strengths": ["ATS matched Python."],
        "weaknesses": [],
        "missing_skills_explanation": [],
        "ats_optimization": [],
        "action_plan": ["Preserve the ATS-matched Python evidence."],
    }
    payload.update(overrides)
    return json.dumps(payload)


def make_resume_tailor_json(**overrides) -> str:
    payload = {
        "tailoring_strategy": "Focus on highlighting Python experience in projects.",
        "suggestions": [
            {
                "section": "experience",
                "original": "Developed backend web apps using Python.",
                "suggested": "Engineered scalable backend REST microservices using Python.",
                "reason": "Emphasizes matched core language skill and Backend experience."
            }
        ],
    }
    payload.update(overrides)
    return json.dumps(payload)


def make_cover_letter_json(**overrides) -> str:
    payload = {
        "paragraphs": [
            {
                "section": "introduction",
                "title": "Opening Statement",
                "content": "I am writing to express my interest in the Python Engineer position.",
                "supporting_evidence": [
                    {
                        "source": "ATS matched_skills",
                        "evidence": "Matched core skill: Python"
                    }
                ]
            }
        ],
    }
    payload.update(overrides)
    return json.dumps(payload)


class MockProvider(BaseAIProvider):
    """In-process provider that never makes network calls."""

    def __init__(self, response_content: str | None = None):
        self.response_content = (
            make_resume_feedback_json() if response_content is None else response_content
        )
        self.model = "mock-model"

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        return make_provider_response(self.response_content)


class FailingProvider(BaseAIProvider):
    """Provider that always raises AIRateLimitError."""

    def __init__(self):
        self.model = "failing-model"

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        raise AIRateLimitError("Rate limit exceeded.")


@pytest.mark.parametrize(("path", "output", "request_type", "response_type"), [
    ("/ai/resume-feedback", make_resume_feedback_json,
     "ResumeFeedbackRequest", "ResumeFeedbackResponse"),
    ("/ai/tailor", make_resume_tailor_json, "ResumeTailorRequest", "ResumeTailorResponse"),
    ("/ai/cover-letter", make_cover_letter_json, "CoverLetterRequest", "CoverLetterResponse"),
])
def test_ai_routes_keep_contracts_and_exclude_resume_evidence(
    client, monkeypatch, caplog, path, output, request_type, response_type
):
    from app.api.endpoints.ai import _get_ai_service

    marker = "PRIVATE_RESUME_MARKER"
    provider = MockProvider(response_content=output())
    generate = AsyncMock(wraps=provider.generate)
    provider.generate = generate
    service = AIService(provider=provider)
    monkeypatch.setitem(app.dependency_overrides, _get_ai_service, lambda: service)
    analysis = make_analysis_response(
        resume_evidence={"sections": [
            {"id": "section-1", "label": "unclassified", "text": marker},
        ]}
    )

    # Programmatic callers can pass an AnalysisResponse instance directly.
    direct_request = CoverLetterRequest(job_description="Python", resume_stats=analysis)
    assert "resume_evidence" not in direct_request.resume_stats.model_dump()

    payload = {"job_description": "Python", "resume_stats": analysis.model_dump()}
    with caplog.at_level("INFO", logger="app.services.ai_service"):
        result = client.post(path, json=payload)
    assert result.status_code == 200
    assert marker not in result.text
    assert marker not in caplog.text
    generate.assert_awaited_once()
    (prompt,) = generate.await_args.args
    assert json.loads(prompt.data)["ats_results"]["match_score"] == 75.0
    assert "resume_evidence" not in prompt.data
    assert marker not in prompt.data
    assert marker not in prompt.instructions

    # A missing sibling field would otherwise echo the supplied ATS object.
    del payload["resume_stats"]["match_score"]
    payload["resume_stats"]["resume_evidence"] = {"sections": marker}
    invalid = client.post(path, json=payload)
    assert invalid.status_code == 422
    assert invalid.json()["detail"] == [
        {"loc": ["body", "resume_stats", "match_score"], "type": "missing",
         "msg": "Field required"},
    ]
    assert marker not in invalid.text
    assert marker not in caplog.text
    generate.assert_awaited_once()

    schema = client.get("/openapi.json").json()
    operation = schema["paths"][path]["post"]
    assert operation["requestBody"]["content"]["application/json"]["schema"]["$ref"] == (
        f"#/components/schemas/{request_type}"
    )
    assert operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"] == (
        f"#/components/schemas/{response_type}"
    )
    models = schema["components"]["schemas"]
    ats_ref = models[request_type]["properties"]["resume_stats"]["$ref"]
    assert "resume_evidence" not in models[ats_ref.rsplit("/", 1)[-1]]["properties"]
    assert "resume_evidence" in models["AnalysisResponse"]["properties"]


@pytest.mark.parametrize(("path", "parse", "invalid_output"), [
    ("/ai/resume-feedback", ResponseParser.parse_resume_feedback,
     make_resume_feedback_json(strengths={"PRIVATE_PROVIDER_MARKER": True})),
    ("/ai/tailor", ResponseParser.parse_resume_tailor,
     make_resume_tailor_json(suggestions=[{"section": "PRIVATE_PROVIDER_MARKER"}])),
    ("/ai/cover-letter", ResponseParser.parse_cover_letter,
     make_cover_letter_json(paragraphs=[{"section": "PRIVATE_PROVIDER_MARKER"}])),
])
def test_validation_does_not_expose_provider_output(
    client, monkeypatch, caplog, path, parse, invalid_output
):
    from app.api.endpoints.ai import _get_ai_service

    marker = "PRIVATE_PROVIDER_MARKER"
    with pytest.raises(AIOutputValidationError) as exc:
        parse(invalid_output)
    assert "failed schema validation" in str(exc.value)
    assert marker not in "".join(traceback.format_exception(exc.value))

    provider = MockProvider(response_content=invalid_output)
    monkeypatch.setitem(app.dependency_overrides, _get_ai_service, lambda: AIService(provider))
    result = client.post(path, json={
        "job_description": "Python",
        "resume_stats": make_analysis_response().model_dump(),
    })
    assert result.status_code == 502
    assert result.json() == {"detail": "AI provider returned an invalid response."}
    assert marker not in caplog.text


def test_http_provider_error_does_not_echo_exception(client, monkeypatch, caplog):
    from app.api.endpoints.ai import _get_ai_service

    marker = "PRIVATE_PROVIDER_MARKER"
    provider = MockProvider()
    provider.generate = AsyncMock(side_effect=InvalidAIResponseError(marker))
    monkeypatch.setitem(app.dependency_overrides, _get_ai_service, lambda: AIService(provider))
    result = client.post("/ai/cover-letter", json={
        "job_description": "Python",
        "resume_stats": make_analysis_response().model_dump(),
    })
    assert result.status_code == 502
    assert result.json() == {"detail": "AI provider returned an invalid response."}
    assert "InvalidAIResponseError" in caplog.text
    assert marker not in caplog.text


# ---------------------------------------------------------------------------
# 1. Configuration
# ---------------------------------------------------------------------------

class TestConfiguration:
    def test_project_name_default(self):
        assert settings.PROJECT_NAME == "JobMatch AI"

    def test_ai_provider_default(self):
        assert settings.AI_PROVIDER == "openai"

    def test_ai_model_name_set(self):
        assert settings.AI_MODEL_NAME  # must be a non-empty string

    def test_temperature_in_valid_range(self):
        assert 0.0 <= settings.AI_TEMPERATURE <= 2.0

    def test_max_tokens_positive(self):
        assert settings.AI_MAX_TOKENS > 0

    def test_api_key_optional_default_none(self):
        # If no .env is present, OPENAI_API_KEY defaults to None
        assert settings.OPENAI_API_KEY is None or isinstance(settings.OPENAI_API_KEY, str)


# ---------------------------------------------------------------------------
# 2. Prompt Manager
# ---------------------------------------------------------------------------

class TestPromptManager:
    def test_load_resume_feedback_prompt(self):
        content = PromptManager.get_prompt("resume_feedback", "v1")
        assert isinstance(content, str)
        assert len(content) > 0

    def test_load_tailor_resume_prompt(self):
        content = PromptManager.get_prompt("tailor_resume", "v1")
        assert isinstance(content, str)
        assert len(content) > 0

    def test_load_cover_letter_prompt(self):
        content = PromptManager.get_prompt("cover_letter", "v1")
        assert isinstance(content, str)
        assert len(content) > 0

    def test_load_interview_questions_prompt(self):
        content = PromptManager.get_prompt("interview_questions", "v1")
        assert isinstance(content, str)
        assert len(content) > 0

    def test_default_version_is_v1(self):
        # Calling without version should use v1
        content_explicit = PromptManager.get_prompt("resume_feedback", "v1")
        content_default = PromptManager.get_prompt("resume_feedback")
        assert content_explicit == content_default

    def test_missing_prompt_raises_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            PromptManager.get_prompt("does_not_exist", "v99")

    def test_missing_version_raises_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            PromptManager.get_prompt("resume_feedback", "v999")

    def test_resume_feedback_prompt_defines_the_json_contract(self):
        content = PromptManager.get_prompt("resume_feedback", "v1")

        assert "Return valid JSON only" in content
        assert "{job_description}" in content
        assert "{resume_stats}" in content
        for field in [
            "overall_assessment",
            "strengths",
            "weaknesses",
            "missing_skills_explanation",
            "ats_optimization",
            "action_plan",
        ]:
            assert field in content

        assert "Never recalculate or reinterpret the ATS score" in content
        assert "detect additional skills" in content
        assert "invent resume experience" in content


# ---------------------------------------------------------------------------
# 3. Token Estimation Utility
# ---------------------------------------------------------------------------

class TestTokenEstimation:
    def test_empty_string_returns_zero(self):
        assert estimate_tokens("") == 0

    def test_single_word(self):
        result = estimate_tokens("hello")
        assert result >= 1

    def test_proportional_to_length(self):
        short = estimate_tokens("hello world")
        long = estimate_tokens("hello world foo bar baz qux")
        assert long > short

    def test_returns_integer(self):
        result = estimate_tokens("some text here")
        assert isinstance(result, int)

    def test_whitespace_only_returns_zero(self):
        assert estimate_tokens("   ") == 0


# ---------------------------------------------------------------------------
# 4. Provider Factory
# ---------------------------------------------------------------------------

class TestProviderFactory:
    def test_returns_openai_provider_by_default(self):
        provider = ProviderFactory.get_provider()
        assert isinstance(provider, OpenAIProvider)

    def test_unsupported_provider_raises_error(self):
        with patch.object(settings, "AI_PROVIDER", "unsupported_provider"):
            with pytest.raises(ProviderUnavailableError):
                ProviderFactory.get_provider()


# ---------------------------------------------------------------------------
# 5. Provider Abstraction
# ---------------------------------------------------------------------------

class TestProviderAbstraction:
    @pytest.mark.asyncio
    async def test_mock_provider_implements_interface(self):
        provider = MockProvider()
        assert isinstance(provider, BaseAIProvider)

    @pytest.mark.asyncio
    async def test_mock_provider_returns_provider_response(self):
        provider = MockProvider()
        response = await provider.generate(ProviderRequest("test instructions", "test data"))
        assert isinstance(response, ProviderResponse)
        assert response.provider == "mock"
        assert isinstance(response.content, str)
        assert response.token_usage.total_tokens > 0

    def test_provider_response_has_all_required_fields(self):
        r = make_provider_response("hello")
        assert r.content == "hello"
        assert r.provider == "mock"
        assert r.model == "mock-model"
        assert r.duration_ms >= 0
        assert r.token_usage.total_tokens == 15


# ---------------------------------------------------------------------------
# 6. OpenAI Provider -- mocked SDK
# ---------------------------------------------------------------------------

class TestOpenAIProvider:
    def _make_provider(self, completion: SimpleNamespace):
        client = MagicMock()
        client.chat.completions.create = AsyncMock(return_value=completion)

        with patch.object(settings, "OPENAI_API_KEY", "test-key"):
            with patch("app.providers.openai_provider.AsyncOpenAI", return_value=client) as client_class:
                provider = OpenAIProvider()

        return provider, client, client_class

    @pytest.mark.asyncio
    async def test_generate_returns_provider_independent_response(self):
        provider, client, client_class = self._make_provider(
            make_openai_completion("Useful response", prompt_tokens=11, completion_tokens=7)
        )

        response = await provider.generate(ProviderRequest("test instructions", "test data"))

        client_class.assert_called_once_with(api_key="test-key")
        client.chat.completions.create.assert_awaited_once_with(
            model=settings.AI_MODEL_NAME,
            messages=[
                {"role": "system", "content": "test instructions"},
                {"role": "user", "content": "test data"},
            ],
            temperature=settings.AI_TEMPERATURE,
            max_tokens=settings.AI_MAX_TOKENS,
            store=False,
        )
        assert response.content == "Useful response"
        assert response.provider == "openai"
        assert response.model == settings.AI_MODEL_NAME
        assert response.token_usage == TokenUsage(
            prompt_tokens=11, completion_tokens=7, total_tokens=18
        )
        assert response.duration_ms >= 0

    @pytest.mark.asyncio
    async def test_generate_uses_estimated_tokens_when_usage_is_missing(self):
        provider, _, _ = self._make_provider(
            make_openai_completion("Generated response", None, None)
        )

        response = await provider.generate(ProviderRequest("one two three", "four five"))

        assert response.token_usage.prompt_tokens == (
            estimate_tokens("one two three") + estimate_tokens("four five")
        )
        assert response.token_usage.completion_tokens == estimate_tokens("Generated response")

    @pytest.mark.asyncio
    async def test_generate_rejects_missing_api_key_without_calling_sdk(self):
        with patch.object(settings, "OPENAI_API_KEY", None):
            with patch("app.providers.openai_provider.AsyncOpenAI") as client_class:
                provider = OpenAIProvider()
                with pytest.raises(InvalidAPIKeyError):
                    await provider.generate(ProviderRequest("instructions", "{}"))

        client_class.assert_not_called()

    @pytest.mark.parametrize(
        ("exception_name", "expected_exception"),
        [
            ("AuthenticationError", InvalidAPIKeyError),
            ("APITimeoutError", AITimeoutError),
            ("RateLimitError", AIRateLimitError),
            ("APIConnectionError", ProviderUnavailableError),
            ("APIStatusError", ProviderUnavailableError),
        ],
    )
    @pytest.mark.asyncio
    async def test_generate_translates_sdk_errors(self, exception_name, expected_exception):
        class FakeSDKError(Exception):
            pass

        provider, client, _ = self._make_provider(make_openai_completion())
        client.chat.completions.create.side_effect = FakeSDKError("sdk failure")

        with patch("app.providers.openai_provider." + exception_name, FakeSDKError):
            with pytest.raises(expected_exception):
                await provider.generate(ProviderRequest("instructions", "{}"))

    @pytest.mark.parametrize(
        "completion",
        [
            SimpleNamespace(choices=[], usage=None),
            make_openai_completion(None),
            make_openai_completion("   "),
        ],
    )
    @pytest.mark.asyncio
    async def test_generate_rejects_malformed_sdk_responses(self, completion):
        provider, _, _ = self._make_provider(completion)

        with pytest.raises(InvalidAIResponseError):
            await provider.generate(ProviderRequest("instructions", "{}"))


# ---------------------------------------------------------------------------
# 7. Resume feedback prompt evaluation fixtures
# ---------------------------------------------------------------------------

class TestResumeFeedbackExamples:
    @staticmethod
    def _load_examples():
        fixture_path = Path(__file__).parent / "fixtures" / "resume_feedback_examples.json"
        return json.loads(fixture_path.read_text(encoding="utf-8"))

    def test_examples_cover_required_ats_scenarios(self):
        scenarios = {example["scenario"] for example in self._load_examples()}

        assert scenarios == {
            "excellent_resume_high_ats_score",
            "average_resume",
            "poor_resume_very_low_ats_score",
            "missing_core_technologies",
        }

    @pytest.mark.parametrize("example", _load_examples.__func__())
    def test_example_outputs_match_resume_feedback_contract(self, example):
        response = ResumeFeedbackResponse.model_validate(example["output"])

        assert response.overall_assessment
        assert len(response.action_plan) <= 3
        assert all(isinstance(item, str) and item for item in response.action_plan)


# ---------------------------------------------------------------------------
# 8. AIService — mocked provider
# ---------------------------------------------------------------------------

class TestAIService:
    def test_service_instantiates_with_mock_provider(self):
        service = AIService(provider=MockProvider())
        assert service._provider is not None

    @pytest.mark.asyncio
    async def test_generate_resume_feedback_returns_validated_response(self):
        service = AIService(provider=MockProvider())
        request = ResumeFeedbackRequest(
            job_description="Backend developer role",
            resume_stats=make_analysis_response(),
        )
        response = await service.generate_resume_feedback(request
        )
        assert response.overall_assessment == "The ATS analysis reports a strong match."
        assert response.strengths == ["ATS matched Python."]
        assert response.weaknesses == []
        assert response.missing_skills_explanation == []
        assert response.ats_optimization == []
        assert response.action_plan == ["Preserve the ATS-matched Python evidence."]

    @pytest.mark.parametrize(
        ("response_content", "diagnostic"),
        [
            ("not-json", "not valid JSON"),
            ("{}", "failed schema validation"),
            (
                make_resume_feedback_json(strengths="Python"),
                "failed schema validation",
            ),
            ("", "is empty"),
            (
                make_resume_feedback_json(unexpected="value"),
                "failed schema validation",
            ),
        ],
    )
    @pytest.mark.asyncio
    async def test_generate_resume_feedback_rejects_invalid_model_output(
        self, response_content, diagnostic
    ):
        service = AIService(provider=MockProvider(response_content=response_content))
        request = ResumeFeedbackRequest(job_description="Backend role", resume_stats=make_analysis_response())

        with pytest.raises(AIOutputValidationError, match=diagnostic):
            await service.generate_resume_feedback(request
            )

    @pytest.mark.asyncio
    async def test_tailor_resume_returns_validated_response(self):
        service = AIService(provider=MockProvider(response_content=make_resume_tailor_json()))
        request = ResumeTailorRequest(
            job_description="Full stack developer",
            resume_stats=make_analysis_response(),
        )
        response = await service.tailor_resume(request)
        assert response.tailoring_strategy
        assert len(response.suggestions) == 1
        assert response.suggestions[0].section.value == "experience"

    @pytest.mark.asyncio
    async def test_tailor_resume_rejects_invalid_section_enum(self):
        invalid_json = json.dumps({
            "tailoring_strategy": "Strategy summary",
            "suggestions": [
                {
                    "section": "hobbies",  # Invalid enum value
                    "original": "Playing guitar",
                    "suggested": "Team player",
                    "reason": "Invalid section"
                }
            ]
        })
        service = AIService(provider=MockProvider(response_content=invalid_json))
        request = ResumeTailorRequest(
            job_description="Full stack developer",
            resume_stats=make_analysis_response(),
        )
        with pytest.raises(AIOutputValidationError):
            await service.tailor_resume(request)

    @pytest.mark.asyncio
    async def test_generate_cover_letter_returns_validated_response(self):
        service = AIService(provider=MockProvider(response_content=make_cover_letter_json()))
        request = CoverLetterRequest(
            job_description="Engineer at Acme Corp",
            resume_stats=make_analysis_response(),
        )
        response = await service.generate_cover_letter(request)
        assert len(response.paragraphs) == 1
        assert response.paragraphs[0].section.value == "introduction"
        assert response.paragraphs[0].supporting_evidence[0].source == "ATS matched_skills"

    @pytest.mark.asyncio
    async def test_generate_cover_letter_rejects_zero_paragraphs(self):
        zero_para_json = json.dumps({"paragraphs": []})
        service = AIService(provider=MockProvider(response_content=zero_para_json))
        request = CoverLetterRequest(
            job_description="Engineer at Acme Corp",
            resume_stats=make_analysis_response(),
        )
        with pytest.raises(AIOutputValidationError, match="at least one paragraph"):
            await service.generate_cover_letter(request)

    @pytest.mark.asyncio
    async def test_generate_cover_letter_rejects_duplicate_sections(self):
        dup_section_json = json.dumps({
            "paragraphs": [
                {
                    "section": "introduction",
                    "title": "Intro 1",
                    "content": "First intro paragraph.",
                    "supporting_evidence": [{"source": "s1", "evidence": "e1"}]
                },
                {
                    "section": "introduction",
                    "title": "Intro 2",
                    "content": "Second intro paragraph.",
                    "supporting_evidence": [{"source": "s2", "evidence": "e2"}]
                }
            ]
        })
        service = AIService(provider=MockProvider(response_content=dup_section_json))
        request = CoverLetterRequest(
            job_description="Engineer at Acme Corp",
            resume_stats=make_analysis_response(),
        )
        with pytest.raises(AIOutputValidationError, match="duplicate section types"):
            await service.generate_cover_letter(request)

    @pytest.mark.asyncio
    async def test_generate_cover_letter_rejects_invalid_section_enum(self):
        invalid_enum_json = json.dumps({
            "paragraphs": [
                {
                    "section": "unsupported_section",
                    "title": "Title",
                    "content": "Content",
                    "supporting_evidence": []
                }
            ]
        })
        service = AIService(provider=MockProvider(response_content=invalid_enum_json))
        request = CoverLetterRequest(
            job_description="Engineer at Acme Corp",
            resume_stats=make_analysis_response(),
        )
        with pytest.raises(AIOutputValidationError):
            await service.generate_cover_letter(request)

    @pytest.mark.asyncio
    async def test_generate_interview_questions_returns_stub(self):
        service = AIService(provider=MockProvider())
        request = InterviewQuestionsRequest(
            job_description="Senior Python developer",
            resume_stats=make_analysis_response(),
        )
        response = await service.generate_interview_questions(request
        )
        assert isinstance(response.questions, list)

    @pytest.mark.asyncio
    async def test_provider_exception_propagates(self):
        service = AIService(provider=FailingProvider())
        request = ResumeFeedbackRequest(
            job_description="any",
            resume_stats=make_analysis_response(),
        )
        with pytest.raises(AIRateLimitError):
            await service.generate_resume_feedback(request
            )

    @pytest.mark.asyncio
    async def test_service_logs_on_success(self, caplog):
        import logging
        service = AIService(provider=MockProvider())
        request = ResumeFeedbackRequest(
            job_description="any",
            resume_stats=make_analysis_response(),
        )
        with caplog.at_level(logging.INFO, logger="app.services.ai_service"):
            await service.generate_resume_feedback(request
            )
        assert any("ai_operation" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_service_logs_on_failure(self, caplog):
        import logging
        service = AIService(provider=FailingProvider())
        request = ResumeFeedbackRequest(job_description="any", resume_stats=make_analysis_response())
        with caplog.at_level(logging.ERROR, logger="app.services.ai_service"):
            with pytest.raises(AIRateLimitError):
                await service.generate_resume_feedback(request
                )
        assert any("ai_operation" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# 7. Custom Exception Hierarchy
# ---------------------------------------------------------------------------

class TestExceptions:
    def test_all_exceptions_are_ai_exception_subclasses(self):
        for exc_class in [
            ProviderUnavailableError,
            InvalidAPIKeyError,
            AITimeoutError,
            AIRateLimitError,
            InvalidAIResponseError,
            AIOutputValidationError,
        ]:
            assert issubclass(exc_class, AIException)

    def test_all_exceptions_are_python_exceptions(self):
        for exc_class in [
            AIException,
            ProviderUnavailableError,
            InvalidAPIKeyError,
            AITimeoutError,
            AIRateLimitError,
            InvalidAIResponseError,
            AIOutputValidationError,
        ]:
            assert issubclass(exc_class, Exception)

    def test_raise_and_catch_provider_unavailable(self):
        with pytest.raises(ProviderUnavailableError):
            raise ProviderUnavailableError("Provider is down")

    def test_raise_and_catch_via_base_class(self):
        with pytest.raises(AIException):
            raise AIRateLimitError("Rate limit hit")

    def test_exception_carries_message(self):
        exc = InvalidAPIKeyError("Key is wrong")
        assert str(exc) == "Key is wrong"


# ---------------------------------------------------------------------------
# 9. Prompt Rendering
# ---------------------------------------------------------------------------

class TestPromptRender:
    def test_render_substitutes_job_description(self):
        rendered = PromptManager.render(
            "resume_feedback",
            "v1",
            job_description="Python developer at Acme",
            resume_stats="{}",
        )
        assert "Python developer at Acme" in rendered
        assert "{job_description}" not in rendered

    def test_render_substitutes_resume_stats(self):
        rendered = PromptManager.render(
            "resume_feedback",
            "v1",
            job_description="any",
            resume_stats='{"match_score": 80}',
        )
        assert '{"match_score": 80}' in rendered
        assert "{resume_stats}" not in rendered

    def test_render_raises_key_error_on_missing_variable(self):
        with pytest.raises(KeyError):
            PromptManager.render(
                "resume_feedback",
                "v1",
                job_description="only one of two required vars",
                # resume_stats deliberately omitted
            )

    @pytest.mark.asyncio
    async def test_service_sends_formatted_prompt_not_raw_template(self):
        """Generation receives the job data separately from the trusted template text."""
        received_prompts: list[ProviderRequest] = []

        class CapturingProvider(BaseAIProvider):
            model = "capturing"

            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                received_prompts.append(request)
                return make_provider_response(make_resume_feedback_json())

        service = AIService(provider=CapturingProvider())
        request = ResumeFeedbackRequest(
            job_description="Backend engineer at Acme",
            resume_stats=make_analysis_response(),
        )
        await service.generate_resume_feedback(request
        )

        assert len(received_prompts) == 1
        sent = received_prompts[0]
        assert "{job_description}" not in sent.instructions
        assert "{resume_stats}" not in sent.instructions
        assert "Backend engineer at Acme" not in sent.instructions
        assert json.loads(sent.data)["job_description"] == "Backend engineer at Acme"
        assert json.loads(sent.data)["ats_results"] == request.resume_stats.model_dump()


# ---------------------------------------------------------------------------
# 10. AI Endpoint (HTTP layer)
# ---------------------------------------------------------------------------

class TestAIEndpoint:
    """Tests the HTTP adapter layer. Every test injects a MockProvider to avoid any network calls."""

    @staticmethod
    def _client_with_provider(provider: BaseAIProvider) -> TestClient:
        """Returns a TestClient whose AIService is backed by the given provider."""
        from app.api.endpoints import ai as ai_module
        from app.services.ai_service import AIService

        test_service = AIService(provider=provider)
        app.dependency_overrides[ai_module._get_ai_service] = lambda: test_service
        client = TestClient(app, raise_server_exceptions=False)
        return client

    def teardown_method(self, _method):
        """Clear dependency overrides after every test."""
        app.dependency_overrides.clear()

    def _valid_payload(self) -> dict:
        return {
            "job_description": "Backend engineer requiring Python and Docker.",
            "resume_stats": make_analysis_response().model_dump(),
        }

    def test_valid_request_returns_200_with_feedback(self):
        client = self._client_with_provider(MockProvider())
        resp = client.post("/ai/resume-feedback", json=self._valid_payload())
        assert resp.status_code == 200
        body = resp.json()
        assert "overall_assessment" in body
        assert isinstance(body["strengths"], list)
        assert isinstance(body["action_plan"], list)

    def test_missing_job_description_returns_422_before_ai(self):
        """FastAPI request validation must reject malformed bodies without calling AIService."""
        client = self._client_with_provider(MockProvider())
        payload = self._valid_payload()
        del payload["job_description"]
        resp = client.post("/ai/resume-feedback", json=payload)
        assert resp.status_code == 422

    def test_missing_resume_stats_returns_422_before_ai(self):
        client = self._client_with_provider(MockProvider())
        payload = self._valid_payload()
        del payload["resume_stats"]
        resp = client.post("/ai/resume-feedback", json=payload)
        assert resp.status_code == 422

    def test_rate_limit_error_returns_429(self):
        client = self._client_with_provider(FailingProvider())
        resp = client.post("/ai/resume-feedback", json=self._valid_payload())
        assert resp.status_code == 429

    def test_timeout_error_returns_504(self):
        class TimeoutProvider(BaseAIProvider):
            model = "timeout"
            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                raise AITimeoutError("Timed out.")

        client = self._client_with_provider(TimeoutProvider())
        resp = client.post("/ai/resume-feedback", json=self._valid_payload())
        assert resp.status_code == 504

    def test_output_validation_error_returns_502(self):
        client = self._client_with_provider(MockProvider(response_content="not-json"))
        resp = client.post("/ai/resume-feedback", json=self._valid_payload())
        assert resp.status_code == 502

    def test_invalid_api_key_returns_503(self):
        class NoKeyProvider(BaseAIProvider):
            model = "no-key"
            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                raise InvalidAPIKeyError("No key.")

        client = self._client_with_provider(NoKeyProvider())
        resp = client.post("/ai/resume-feedback", json=self._valid_payload())
        assert resp.status_code == 503

    def test_provider_unavailable_returns_503(self):
        class UnavailableProvider(BaseAIProvider):
            model = "unavailable"
            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                raise ProviderUnavailableError("Down.")

        client = self._client_with_provider(UnavailableProvider())
        resp = client.post("/ai/resume-feedback", json=self._valid_payload())
        assert resp.status_code == 503


class TestTailorEndpoint:
    """Tests the HTTP adapter layer for /ai/tailor."""

    @staticmethod
    def _client_with_provider(provider: BaseAIProvider) -> TestClient:
        """Returns a TestClient whose AIService is backed by the given provider."""
        from app.api.endpoints import ai as ai_module
        from app.services.ai_service import AIService

        test_service = AIService(provider=provider)
        app.dependency_overrides[ai_module._get_ai_service] = lambda: test_service
        client = TestClient(app, raise_server_exceptions=False)
        return client

    def teardown_method(self, _method):
        """Clear dependency overrides after every test."""
        app.dependency_overrides.clear()

    def _valid_payload(self) -> dict:
        return {
            "job_description": "Full stack engineer position.",
            "resume_stats": make_analysis_response().model_dump(),
        }

    def test_valid_request_returns_200_with_tailoring(self):
        client = self._client_with_provider(MockProvider(response_content=make_resume_tailor_json()))
        resp = client.post("/ai/tailor", json=self._valid_payload())
        assert resp.status_code == 200
        body = resp.json()
        assert "tailoring_strategy" in body
        assert isinstance(body["suggestions"], list)
        assert body["suggestions"][0]["section"] == "experience"

    def test_empty_json_object_returns_422_before_ai(self):
        """FastAPI request validation must reject empty object {} without calling AIService."""
        client = self._client_with_provider(MockProvider(response_content=make_resume_tailor_json()))
        resp = client.post("/ai/tailor", json={})
        assert resp.status_code == 422

    def test_missing_job_description_returns_422_before_ai(self):
        client = self._client_with_provider(MockProvider(response_content=make_resume_tailor_json()))
        payload = self._valid_payload()
        del payload["job_description"]
        resp = client.post("/ai/tailor", json=payload)
        assert resp.status_code == 422

    def test_missing_resume_stats_returns_422_before_ai(self):
        client = self._client_with_provider(MockProvider(response_content=make_resume_tailor_json()))
        payload = self._valid_payload()
        del payload["resume_stats"]
        resp = client.post("/ai/tailor", json=payload)
        assert resp.status_code == 422

    def test_rate_limit_error_returns_429(self):
        client = self._client_with_provider(FailingProvider())
        resp = client.post("/ai/tailor", json=self._valid_payload())
        assert resp.status_code == 429

    def test_timeout_error_returns_504(self):
        class TimeoutProvider(BaseAIProvider):
            model = "timeout"
            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                raise AITimeoutError("Timed out.")

        client = self._client_with_provider(TimeoutProvider())
        resp = client.post("/ai/tailor", json=self._valid_payload())
        assert resp.status_code == 504

    def test_output_validation_error_returns_502(self):
        client = self._client_with_provider(MockProvider(response_content="not-json"))
        resp = client.post("/ai/tailor", json=self._valid_payload())
        assert resp.status_code == 502

    def test_invalid_api_key_returns_503(self):
        class NoKeyProvider(BaseAIProvider):
            model = "no-key"
            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                raise InvalidAPIKeyError("No key.")

        client = self._client_with_provider(NoKeyProvider())
        resp = client.post("/ai/tailor", json=self._valid_payload())
        assert resp.status_code == 503

    def test_provider_unavailable_returns_503(self):
        class UnavailableProvider(BaseAIProvider):
            model = "unavailable"
            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                raise ProviderUnavailableError("Down.")

        client = self._client_with_provider(UnavailableProvider())
        resp = client.post("/ai/tailor", json=self._valid_payload())
        assert resp.status_code == 503


class TestCoverLetterEndpoint:
    """Tests the HTTP adapter layer for /ai/cover-letter."""

    @staticmethod
    def _client_with_provider(provider: BaseAIProvider) -> TestClient:
        """Returns a TestClient whose AIService is backed by the given provider."""
        from app.api.endpoints import ai as ai_module
        from app.services.ai_service import AIService

        test_service = AIService(provider=provider)
        app.dependency_overrides[ai_module._get_ai_service] = lambda: test_service
        client = TestClient(app, raise_server_exceptions=False)
        return client

    def teardown_method(self, _method):
        """Clear dependency overrides after every test."""
        app.dependency_overrides.clear()

    def _valid_payload(self) -> dict:
        return {
            "job_description": "Senior Python developer position.",
            "resume_stats": make_analysis_response().model_dump(),
        }

    def test_valid_request_returns_200_with_cover_letter(self):
        client = self._client_with_provider(MockProvider(response_content=make_cover_letter_json()))
        resp = client.post("/ai/cover-letter", json=self._valid_payload())
        assert resp.status_code == 200
        body = resp.json()
        assert "paragraphs" in body
        assert isinstance(body["paragraphs"], list)
        assert len(body["paragraphs"]) > 0
        assert body["paragraphs"][0]["section"] == "introduction"

    def test_openapi_cover_letter_contract(self):
        schema = app.openapi()
        operation = schema["paths"]["/ai/cover-letter"]["post"]
        request_schema = operation["requestBody"]["content"]["application/json"]["schema"]
        response_schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
        assert request_schema["$ref"] == "#/components/schemas/CoverLetterRequest"
        assert response_schema["$ref"] == "#/components/schemas/CoverLetterResponse"

    def test_invalid_requests_do_not_call_provider(self):
        provider = MockProvider(response_content=make_cover_letter_json())
        generate = AsyncMock(wraps=provider.generate)
        provider.generate = generate
        client = self._client_with_provider(provider)
        payload = self._valid_payload()
        for invalid in (
            {},
            {"resume_stats": payload["resume_stats"]},
            {"job_description": payload["job_description"]},
        ):
            assert client.post("/ai/cover-letter", json=invalid).status_code == 422
        generate.assert_not_called()

    def test_request_forwarded_unmutated_to_ai_service(self):
        """Verifies endpoint forwards request to AIService without mutating request body or resume_stats."""
        captured_requests = []

        from app.api.endpoints import ai as ai_module
        from app.services.ai_service import AIService

        class MockService(AIService):
            async def generate_cover_letter(self, request):
                captured_requests.append(request)
                return await super().generate_cover_letter(request)

        test_service = MockService(provider=MockProvider(response_content=make_cover_letter_json()))
        app.dependency_overrides[ai_module._get_ai_service] = lambda: test_service

        client = TestClient(app, raise_server_exceptions=False)
        payload = self._valid_payload()
        resp = client.post("/ai/cover-letter", json=payload)
        assert resp.status_code == 200

        assert len(captured_requests) == 1
        received_req = captured_requests[0]
        assert received_req.job_description == payload["job_description"]
        assert received_req.resume_stats.model_dump() == payload["resume_stats"]

    def test_empty_json_object_returns_422_before_ai(self):
        """FastAPI request validation must reject empty object {} without calling AIService."""
        client = self._client_with_provider(MockProvider(response_content=make_cover_letter_json()))
        resp = client.post("/ai/cover-letter", json={})
        assert resp.status_code == 422

    def test_missing_job_description_returns_422_before_ai(self):
        client = self._client_with_provider(MockProvider(response_content=make_cover_letter_json()))
        payload = self._valid_payload()
        del payload["job_description"]
        resp = client.post("/ai/cover-letter", json=payload)
        assert resp.status_code == 422

    def test_missing_resume_stats_returns_422_before_ai(self):
        client = self._client_with_provider(MockProvider(response_content=make_cover_letter_json()))
        payload = self._valid_payload()
        del payload["resume_stats"]
        resp = client.post("/ai/cover-letter", json=payload)
        assert resp.status_code == 422

    def test_rate_limit_error_returns_429(self):
        client = self._client_with_provider(FailingProvider())
        resp = client.post("/ai/cover-letter", json=self._valid_payload())
        assert resp.status_code == 429

    def test_timeout_error_returns_504(self):
        class TimeoutProvider(BaseAIProvider):
            model = "timeout"
            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                raise AITimeoutError("Timed out.")

        client = self._client_with_provider(TimeoutProvider())
        resp = client.post("/ai/cover-letter", json=self._valid_payload())
        assert resp.status_code == 504

    def test_output_validation_error_returns_502(self):
        client = self._client_with_provider(MockProvider(response_content="not-json"))
        resp = client.post("/ai/cover-letter", json=self._valid_payload())
        assert resp.status_code == 502

    def test_invalid_api_key_returns_503(self):
        class NoKeyProvider(BaseAIProvider):
            model = "no-key"
            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                raise InvalidAPIKeyError("No key.")

        client = self._client_with_provider(NoKeyProvider())
        resp = client.post("/ai/cover-letter", json=self._valid_payload())
        assert resp.status_code == 503

    def test_provider_unavailable_returns_503(self):
        class UnavailableProvider(BaseAIProvider):
            model = "unavailable"
            async def generate(self, request: ProviderRequest) -> ProviderResponse:
                raise ProviderUnavailableError("Down.")

        client = self._client_with_provider(UnavailableProvider())
        resp = client.post("/ai/cover-letter", json=self._valid_payload())
        assert resp.status_code == 503
