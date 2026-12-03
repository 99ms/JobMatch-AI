from pydantic_settings import BaseSettings
from pydantic import ConfigDict, Field
from typing import Optional

class Settings(BaseSettings):
    PROJECT_NAME: str = "JobMatch AI"
    RESUME_EXTRACTED_TEXT_MAX_BYTES: int = Field(default=128 * 1024, gt=0)
    
    # AI Infrastructure Settings
    AI_PROVIDER: str = "openai"
    OPENAI_API_KEY: Optional[str] = None
    AI_MODEL_NAME: str = "gpt-4o"
    AI_TEMPERATURE: float = 0.7
    AI_MAX_TOKENS: int = 1500
    AI_EVIDENCE_ENABLED: bool = False
    AI_EVIDENCE_MAX_BYTES: int = Field(default=128 * 1024, gt=0)

    model_config = ConfigDict(env_file=".env")

settings = Settings()
