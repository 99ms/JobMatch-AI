import React from 'react';
import type { ResumeSection, ResumeTailorResponse, TailoringSuggestion } from '../../types/ai';

interface ResumeTailoringProps {
  tailoring: ResumeTailorResponse;
}

const CANONICAL_SECTION_ORDER: { key: ResumeSection; title: string }[] = [
  { key: 'summary', title: '📝 Professional Summary' },
  { key: 'experience', title: '💼 Work Experience' },
  { key: 'projects', title: '🚀 Key Projects' },
  { key: 'skills', title: '🛠 Technical & Soft Skills' },
  { key: 'education', title: '🎓 Education' },
  { key: 'certifications', title: '📜 Certifications' },
];

export const ResumeTailoring: React.FC<ResumeTailoringProps> = ({ tailoring }) => {
  // Group suggestions by section
  const suggestionsBySection = tailoring.suggestions.reduce<Record<string, TailoringSuggestion[]>>(
    (acc, suggestion) => {
      const sectionKey = suggestion.section.toLowerCase();
      if (!acc[sectionKey]) {
        acc[sectionKey] = [];
      }
      acc[sectionKey].push(suggestion);
      return acc;
    },
    {}
  );

  return (
    <div className="tailoring-section">
      <div className="ai-header">
        <h2>🎯 Targeted Resume Tailoring</h2>
        <p className="ai-subtitle">Section-by-section suggestions to maximize ATS keyword alignment.</p>
      </div>

      {tailoring.tailoring_strategy && (
        <div className="tailoring-strategy-card">
          <h3>📌 Overall Tailoring Strategy</h3>
          <p>{tailoring.tailoring_strategy}</p>
        </div>
      )}

      <div className="section-groups">
        {CANONICAL_SECTION_ORDER.map(({ key, title }) => {
          const suggestions = suggestionsBySection[key];
          // Do not render empty section groups
          if (!suggestions || suggestions.length === 0) {
            return null;
          }

          return (
            <div key={key} className="tailoring-group">
              <h3 className="section-group-title">{title}</h3>
              {suggestions.map((suggestion, idx) => (
                <div key={idx} className="suggestion-card">
                  <div className="diff-box diff-original">
                    <span className="diff-label">Original Content</span>
                    <p>{suggestion.original}</p>
                  </div>
                  <div className="diff-box diff-suggested">
                    <span className="diff-label">Suggested Optimization</span>
                    <p>{suggestion.suggested}</p>
                  </div>
                  <div className="suggestion-reason">
                    <strong>💡 ATS Optimization Reason:</strong> {suggestion.reason}
                  </div>
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
};
