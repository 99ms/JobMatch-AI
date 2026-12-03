from abc import ABC, abstractmethod
from app.schemas.ai import ProviderRequest, ProviderResponse

class BaseAIProvider(ABC):
    """Abstract base class for all AI providers."""
    
    @abstractmethod
    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        """
        Executes a prompt against the AI provider.
        Returns a structured ProviderResponse.
        """
        pass

    def evidence_input_fits(self, request: ProviderRequest) -> bool | None:
        """Return whether the input fits, or None if no budget is supported."""
        return None
