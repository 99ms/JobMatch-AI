import React from 'react';
import type { ResumeFeedbackResponse } from '../../types/ai';

interface AIFeedbackProps {
  feedback: ResumeFeedbackResponse;
}

export const AIFeedback: React.FC<AIFeedbackProps> = ({ feedback }) => {
  const renderList = (items: string[]) => {
    if (!items || items.length === 0) return <p>No feedback provided.</p>;
    return (
      <ul>
        {items.map((item, idx) => (
          <li key={idx}>{item}</li>
        ))}
      </ul>
    );
  };

  return (
    <div className="ai-feedback-section">
      <div className="ai-header">
        <h2>✨ AI Resume Feedback</h2>
        <p className="ai-subtitle">Actionable insights to improve your resume match.</p>
      </div>

      <div className="ai-card overall-assessment">
        <h3>Overall Assessment</h3>
        <p>{feedback.overall_assessment}</p>
      </div>

      <div className="ai-grid">
        <div className="ai-card">
          <h3>🌟 Strengths</h3>
          {renderList(feedback.strengths)}
        </div>

        <div className="ai-card">
          <h3>⚠️ Weaknesses</h3>
          {renderList(feedback.weaknesses)}
        </div>

        <div className="ai-card">
          <h3>🔍 Missing Skills Explanation</h3>
          {renderList(feedback.missing_skills_explanation)}
        </div>

        <div className="ai-card">
          <h3>⚙️ ATS Optimization</h3>
          {renderList(feedback.ats_optimization)}
        </div>
      </div>

      <div className="ai-card action-plan">
        <h3>📋 Action Plan</h3>
        {renderList(feedback.action_plan)}
      </div>
    </div>
  );
};
