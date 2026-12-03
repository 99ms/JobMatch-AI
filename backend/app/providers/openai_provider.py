import logging
import time

from openai import (
    APIConnectionError,
    APIResponseValidationError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    OpenAIError,
    RateLimitError,
)

from app.core.config import settings
from app.core.exceptions import (
    AITimeoutError,
    AIRateLimitError,
    InvalidAIResponseError,
    InvalidAPIKeyError,
    ProviderUnavailableError,
)
from app.providers.base_provider import BaseAIProvider
from app.schemas.ai import ProviderRequest, ProviderResponse, TokenUsage
from app.utils.token_utils import estimate_tokens

# SDK debug records can include request bodies and exceptions containing data.
for namespace in ("openai", "httpx", "httpcore"):
    sdk_logger = logging.getLogger(namespace)
    sdk_logger.setLevel(logging.CRITICAL + 1)
    sdk_logger.addHandler(logging.NullHandler())
    sdk_logger.propagate = False

_GPT_4O_MODELS = frozenset({"gpt-4o", "gpt-4o-2024-11-20"})
_CONTEXT_WINDOW = 128_000
_MAX_OUTPUT_TOKENS = 16_384
_MESSAGE_FRAMING_RESERVE = 64
_SAFETY_RESERVE = 2_048


class OpenAIProvider(BaseAIProvider):
    """OpenAI implementation of the provider-agnostic AI interface."""
    
    def __init__(self):
        self.model = settings.AI_MODEL_NAME
        self.max_output_tokens = settings.AI_MAX_TOKENS
        self.api_key = settings.OPENAI_API_KEY
        self._client = AsyncOpenAI(api_key=self.api_key) if self.api_key else None

    def evidence_input_fits(self, request: ProviderRequest) -> bool | None:
        if self.model not in _GPT_4O_MODELS or not 1 <= self.max_output_tokens <= _MAX_OUTPUT_TOKENS:
            return None
        # GPT-4o uses byte-level BPE: one token per UTF-8 byte is a conservative
        # bound for the content. Reserve separately for server-side framing.
        content_bound = len(request.instructions.encode("utf-8")) + len(request.data.encode("utf-8"))
        return (
            content_bound + _MESSAGE_FRAMING_RESERVE + _SAFETY_RESERVE + self.max_output_tokens
            <= _CONTEXT_WINDOW
        )

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        if not self.api_key or self._client is None:
            raise InvalidAPIKeyError("OPENAI_API_KEY is not configured.")

        start_time = time.monotonic()

        try:
            completion = await self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": request.instructions},
                    {"role": "user", "content": request.data},
                ],
                temperature=settings.AI_TEMPERATURE,
                max_tokens=self.max_output_tokens,
                store=False,
            )
        except AuthenticationError:
            raise InvalidAPIKeyError("OpenAI rejected the configured API key.") from None
        except APITimeoutError:
            raise AITimeoutError("OpenAI request timed out.") from None
        except RateLimitError:
            raise AIRateLimitError("OpenAI rate limit exceeded.") from None
        except APIResponseValidationError:
            raise InvalidAIResponseError("OpenAI returned an invalid response.") from None
        except (APIConnectionError, APIStatusError, OpenAIError):
            raise ProviderUnavailableError("OpenAI service is unavailable.") from None

        content = self._extract_content(completion)
        usage = getattr(completion, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None)
        completion_tokens = getattr(usage, "completion_tokens", None)

        if prompt_tokens is None:
            prompt_tokens = estimate_tokens(request.instructions) + estimate_tokens(request.data)
        if completion_tokens is None:
            completion_tokens = estimate_tokens(content)

        return ProviderResponse(
            content=content,
            token_usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens
            ),
            provider="openai",
            model=self.model,
            duration_ms=int((time.monotonic() - start_time) * 1000),
        )

    @staticmethod
    def _extract_content(completion: object) -> str:
        choices = getattr(completion, "choices", None)
        if not choices:
            raise InvalidAIResponseError("OpenAI returned no completion choices.")

        content = getattr(getattr(choices[0], "message", None), "content", None)
        if not isinstance(content, str) or not content.strip():
            raise InvalidAIResponseError("OpenAI returned an empty completion message.")

        return content
