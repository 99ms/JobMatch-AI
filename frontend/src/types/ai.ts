import type { AnalysisResponse } from "./resume";

export type ResumeSection =
  | "summary"
  | "experience"
  | "projects"
  | "skills"
  | "education"
  | "certifications";

export interface ResumeFeedbackRequest {
  job_description: string;
  resume_stats: AnalysisResponse;
}

export interface ResumeFeedbackResponse {
  overall_assessment: string;
  strengths: string[];
  weaknesses: string[];
  missing_skills_explanation: string[];
  ats_optimization: string[];
  action_plan: string[];
}

export interface TailoringSuggestion {
  section: ResumeSection;
  original: string;
  suggested: string;
  reason: string;
}

export interface ResumeTailorRequest {
  job_description: string;
  resume_stats: AnalysisResponse;
}

export interface ResumeTailorResponse {
  tailoring_strategy: string;
  suggestions: TailoringSuggestion[];
}
