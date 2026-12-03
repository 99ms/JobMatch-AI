import type {
  ResumeFeedbackRequest,
  ResumeFeedbackResponse,
  ResumeTailorRequest,
  ResumeTailorResponse,
} from "../types/ai";
import type { ATSAnalysis } from "../types/resume";

const API_BASE_URL = 'http://127.0.0.1:8000';

function serializeAIRequest({ job_description, resume_stats }: ResumeFeedbackRequest): string {
  const {
    filename, match_score, matching_keywords, missing_keywords,
    matched_skills, missing_skills, statistics, sections,
  } = resume_stats;
  const ats: ATSAnalysis = {
    filename, match_score, matching_keywords, missing_keywords,
    matched_skills, missing_skills, statistics, sections,
  };
  return JSON.stringify({ job_description, resume_stats: ats });
}

const HTTP_ERROR_MAP: Record<number, string> = {
  422: "The request data was invalid. Please ensure all required information is provided.",
  429: "We're currently experiencing high traffic. Please wait a moment and try again.",
  502: "The AI generated an invalid response. Please try generating the result again.",
  503: "The AI service is currently unavailable. Please try again later.",
  504: "The AI generation took too long and timed out. Please try again.",
};

async function postAI<T>(
  path: string,
  request: ResumeFeedbackRequest,
  fallback: string,
): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: serializeAIRequest(request),
  }).catch(() => {
    throw new Error("Unable to connect to the AI service. Please check your connection and try again.");
  });

  if (!response.ok) {
    console.error(`AI request failed (HTTP ${response.status}).`);
    throw new Error(HTTP_ERROR_MAP[response.status] || fallback);
  }

  return response.json().catch(() => {
    throw new Error("The AI service returned an unreadable response. Please try again.");
  });
}

export const generateResumeFeedback = (request: ResumeFeedbackRequest) =>
  postAI<ResumeFeedbackResponse>(
    "/ai/resume-feedback",
    request,
    "An unexpected error occurred while generating AI feedback. Please try again.",
  );

export const generateResumeTailoring = (request: ResumeTailorRequest) =>
  postAI<ResumeTailorResponse>(
    "/ai/tailor",
    request,
    "An unexpected error occurred while generating resume tailoring suggestions. Please try again.",
  );
