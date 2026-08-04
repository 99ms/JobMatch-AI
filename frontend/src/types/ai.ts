import type { AnalysisResponse } from "./resume";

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
