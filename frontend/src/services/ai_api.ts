import type {
  ResumeFeedbackRequest,
  ResumeFeedbackResponse,
  ResumeTailorRequest,
  ResumeTailorResponse,
} from "../types/ai";

const API_BASE_URL = 'http://127.0.0.1:8000';

const HTTP_ERROR_MAP: Record<number, string> = {
  422: "The request data was invalid. Please ensure all required information is provided.",
  429: "We're currently experiencing high traffic. Please wait a moment and try again.",
  502: "The AI generated an invalid response. Please try generating the result again.",
  503: "The AI service is currently unavailable. Please try again later.",
  504: "The AI generation took too long and timed out. Please try again.",
};

export const generateResumeFeedback = async (
  request: ResumeFeedbackRequest
): Promise<ResumeFeedbackResponse> => {
  try {
    const response = await fetch(`${API_BASE_URL}/ai/resume-feedback`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(request),
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      console.error(`AI API Error (${response.status}):`, errorData.detail || 'Unknown error');
      const userMessage =
        HTTP_ERROR_MAP[response.status] ||
        "An unexpected error occurred while generating AI feedback. Please try again.";
      throw new Error(userMessage);
    }

    return await response.json();
  } catch (error: unknown) {
    if (error instanceof Error) {
      if (
        Object.values(HTTP_ERROR_MAP).includes(error.message) ||
        error.message.includes("unexpected error")
      ) {
        throw error;
      }
    }
    console.error('AI API Network/Unexpected Error:', error);
    throw new Error("Unable to connect to the AI service. Please check your connection and try again.", {
      cause: error,
    });
  }
};

export const generateResumeTailoring = async (
  request: ResumeTailorRequest
): Promise<ResumeTailorResponse> => {
  try {
    const response = await fetch(`${API_BASE_URL}/ai/tailor`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(request),
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      console.error(`AI Tailor API Error (${response.status}):`, errorData.detail || 'Unknown error');
      const userMessage =
        HTTP_ERROR_MAP[response.status] ||
        "An unexpected error occurred while generating resume tailoring suggestions. Please try again.";
      throw new Error(userMessage);
    }

    return await response.json();
  } catch (error: unknown) {
    if (error instanceof Error) {
      if (
        Object.values(HTTP_ERROR_MAP).includes(error.message) ||
        error.message.includes("unexpected error")
      ) {
        throw error;
      }
    }
    console.error('AI Tailor API Network/Unexpected Error:', error);
    throw new Error("Unable to connect to the AI service. Please check your connection and try again.", {
      cause: error,
    });
  }
};
