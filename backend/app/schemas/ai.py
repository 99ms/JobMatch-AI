from dataclasses import dataclass, field
from enum import Enum
from typing import Annotated, List, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.resume import ATSAnalysis, ResumeEvidenceSection

class ResumeSection(str, Enum):
    SUMMARY = "summary"
    EXPERIENCE = "experience"
    PROJECTS = "projects"
    SKILLS = "skills"
    EDUCATION = "education"
    CERTIFICATIONS = "certifications"

# --- Provider Independent Models ---

@dataclass(frozen=True, slots=True)
class ProviderRequest:
    instructions: str = field(repr=False)
    data: str = field(repr=False)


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

class BaseAIRequest(BaseModel):
    job_description: str
    resume_stats: ATSAnalysis

NonblankText = Annotated[str, StringConstraints(pattern=r"\S")]


class CandidateEvidenceSection(ResumeEvidenceSection):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: NonblankText
    label: NonblankText
    text: NonblankText = Field(repr=False)


class CandidateEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    sections: list[CandidateEvidenceSection] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        if len({section.id for section in self.sections}) != len(self.sections):
            raise ValueError("Evidence section IDs must be unique.")
        return self


class EvidenceAIRequest(BaseAIRequest):
    resume_evidence: CandidateEvidence | None = Field(default=None, repr=False)


class ResumeFeedbackRequest(EvidenceAIRequest):
    pass

class ResumeTailorRequest(EvidenceAIRequest):
    pass

class CoverLetterRequest(EvidenceAIRequest):
    pass

class InterviewQuestionsRequest(BaseAIRequest):
    pass

class CandidateEvidenceCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: NonblankText
    exact_excerpt: NonblankText


class WordingObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observation: NonblankText
    citation: CandidateEvidenceCitation

class ResumeFeedbackResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_assessment: str
    strengths: List[str]
    weaknesses: List[str]
    missing_skills_explanation: List[str]
    ats_optimization: List[str]
    action_plan: List[str]
    wording_observations: list[WordingObservation] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

class TailoringSuggestion(BaseModel):
    section: ResumeSection
    original: str
    suggested: str
    reason: str
    evidence_id: NonblankText | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

class ResumeTailorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tailoring_strategy: str
    suggestions: List[TailoringSuggestion]

class CoverLetterSection(str, Enum):
    INTRODUCTION = "introduction"
    EXPERIENCE = "experience"
    SKILLS = "skills"
    MOTIVATION = "motivation"
    CLOSING = "closing"

class EvidenceItem(BaseModel):
    source: str
    evidence: str

class CoverLetterParagraph(BaseModel):
    section: CoverLetterSection
    title: str
    content: str
    supporting_evidence: List[EvidenceItem]
    candidate_evidence: list[CandidateEvidenceCitation] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

class CoverLetterResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paragraphs: List[CoverLetterParagraph]

class InterviewQuestionsResponse(BaseModel):
    questions: List[str]
