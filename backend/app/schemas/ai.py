from enum import Enum
from pydantic import BaseModel, ConfigDict
from typing import List
from app.schemas.resume import AnalysisResponse

class ResumeSection(str, Enum):
    SUMMARY = "summary"
    EXPERIENCE = "experience"
    PROJECTS = "projects"
    SKILLS = "skills"
    EDUCATION = "education"
    CERTIFICATIONS = "certifications"

# --- Provider Independent Models ---

class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

class ProviderResponse(BaseModel):
    content: str
    token_usage: TokenUsage
    provider: str
    model: str
    duration_ms: int

# --- Future Operation Requests ---
# These are placeholders for Milestone 3, representing structured JSON the AI will consume.

class BaseAIRequest(BaseModel):
    job_description: str
    resume_stats: AnalysisResponse  # Strongly-typed structured ATS output

class ResumeFeedbackRequest(BaseAIRequest):
    pass

class ResumeTailorRequest(BaseAIRequest):
    pass

class CoverLetterRequest(BaseAIRequest):
    pass

class InterviewQuestionsRequest(BaseAIRequest):
    pass

# --- Future Operation Responses ---

class ResumeFeedbackResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_assessment: str
    strengths: List[str]
    weaknesses: List[str]
    missing_skills_explanation: List[str]
    ats_optimization: List[str]
    action_plan: List[str]

class TailoringSuggestion(BaseModel):
    section: ResumeSection
    original: str
    suggested: str
    reason: str

class ResumeTailorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tailoring_strategy: str
    suggestions: List[TailoringSuggestion]

class CoverLetterResponse(BaseModel):
    cover_letter: str

class InterviewQuestionsResponse(BaseModel):
    questions: List[str]
