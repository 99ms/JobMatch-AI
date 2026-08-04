import { useState } from "react";
import { analyzeResume } from "./services/api";
import { generateResumeFeedback } from "./services/ai_api";
import type { AnalysisResponse } from "./types/resume";
import type { ResumeFeedbackResponse } from "./types/ai";
import { AIFeedback } from "./components/features/AIFeedback";
import "./App.css";

function App() {
  const [file, setFile] = useState<File | null>(null);
  const [jobDescription, setJobDescription] = useState("");
  const [result, setResult] = useState<AnalysisResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const [aiResult, setAiResult] = useState<ResumeFeedbackResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState("");

  const handleAnalyze = async () => {
    if (!file) {
      alert("Please select a resume.");
      return;
    }

    if (!jobDescription.trim()) {
      alert("Please enter a job description.");
      return;
    }

    setErrorMsg("");
    setAiResult(null); // Clear previous AI results when analyzing a new resume
    setAiError("");
    try {
      setLoading(true);
      const data = await analyzeResume({ file, jobDescription });
      setResult(data);
    } catch (error: unknown) {
      console.error(error);
      const msg = error instanceof Error ? error.message : "Analysis failed.";
      setErrorMsg(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleGenerateFeedback = async () => {
    if (!result) return;
    
    setAiError("");
    try {
      setAiLoading(true);
      const data = await generateResumeFeedback({
        job_description: jobDescription,
        resume_stats: result,
      });
      setAiResult(data);
    } catch (error: unknown) {
      console.error(error);
      const msg = error instanceof Error ? error.message : "Failed to generate AI feedback.";
      setAiError(msg);
    } finally {
      setAiLoading(false);
    }
  };

  return (
    <div className="app">
      <div className="container">
        <h1 className="title">JobMatch AI</h1>
        <p className="subtitle">AI Resume & Job Match Analyzer</p>

        <div className="section">
          <h3>Upload Resume</h3>
          <input
            type="file"
            accept=".pdf"
            onChange={(e) => {
              if (e.target.files) {
                setFile(e.target.files[0]);
              }
            }}
          />
          {file && (
            <p>
              <strong>Selected:</strong> {file.name}
            </p>
          )}
        </div>

        <div className="section">
          <h3>Job Description</h3>
          <textarea
            value={jobDescription}
            onChange={(e) => setJobDescription(e.target.value)}
            placeholder="Paste the job description here..."
          />
        </div>

        {errorMsg && <div className="error">{errorMsg}</div>}

        <button onClick={handleAnalyze} disabled={loading || aiLoading}>
          {loading ? "Analyzing..." : "Analyze Resume"}
        </button>

        {result && (
          <div className="results">
            <div className="score-card">
              <h2>ATS Match Score</h2>
              <div className="score">{result.match_score}%</div>
              
              <div className="statistics">
                <p>Required Skills Found: {result.statistics.total_required_skills}</p>
                <p>Skills Matched: {result.statistics.total_matched_skills}</p>
                <p>Coverage: {result.statistics.coverage_percentage}%</p>
              </div>
            </div>

            <div className="structured-grid">
              <div className="keyword-box">
                <h3>✅ Matched Skills</h3>
                {result.matched_skills.length === 0 ? (
                  <p>No matches found.</p>
                ) : (
                  result.matched_skills.map((cat, idx) => (
                    <div key={idx} className="category-group">
                      <h4 className="category-title">{cat.category.toUpperCase()}</h4>
                      <ul>
                        {cat.matched_skills.map((skill) => (
                          <li key={skill}>{skill}</li>
                        ))}
                      </ul>
                    </div>
                  ))
                )}
              </div>

              <div className="keyword-box">
                <h3>❌ Missing Skills</h3>
                {result.missing_skills.length === 0 ? (
                  <p>No missing skills!</p>
                ) : (
                  result.missing_skills.map((cat, idx) => (
                    <div key={idx} className="category-group">
                      <h4 className="category-title">{cat.category.toUpperCase()}</h4>
                      <ul>
                        {cat.missing_skills.map((skill) => (
                          <li key={skill}>{skill}</li>
                        ))}
                      </ul>
                    </div>
                  ))
                )}
              </div>
            </div>

            {aiError && <div className="error" style={{marginTop: '20px', color: 'red'}}>{aiError}</div>}
            
            <button 
              className="ai-generate-button" 
              onClick={handleGenerateFeedback} 
              disabled={aiLoading || loading}
            >
              {aiLoading ? "Generating AI Feedback..." : aiResult ? "Regenerate AI Feedback" : "Generate AI Feedback"}
            </button>

            {aiResult && <AIFeedback feedback={aiResult} />}
          </div>
        )}
      </div>
    </div>
  );
}

export default App;