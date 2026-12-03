import logging
from unittest.mock import Mock

import pytest
from pdfplumber.utils.exceptions import PdfminerException

from app.api.endpoints import resume
from app.services import pdf_service
from app.services.section_service import extract_resume_evidence


def test_evidence_preserves_order_repeated_headings_and_exact_text():
    blocks = [
        "PRIVATE_RESUME_MARKER\r\n  résumé\r\n\r\n",
        "Experience:\r\n\tBuilt a tool.  \r\nUnrecognized Heading\r\nDetails\n",
        "SKILLS\nPython\n",
        "EXPERIENCE-\nSecond entry",
    ]
    text = "".join(blocks)
    evidence = extract_resume_evidence(text)

    assert evidence == extract_resume_evidence(text)
    assert [section.id for section in evidence.sections] == [
        "section-1", "section-2", "section-3", "section-4"
    ]
    assert [section.label for section in evidence.sections] == [
        "unclassified", "experience", "skills", "experience"
    ]
    assert [section.text for section in evidence.sections] == blocks
    assert "".join(section.text for section in evidence.sections) == text


def test_headingless_resume_is_unclassified():
    text = "  résumé\n\tWorked on an internal tool.\n"
    (section,) = extract_resume_evidence(text).sections
    assert (section.id, section.label, section.text) == ("section-1", "unclassified", text)
    assert extract_resume_evidence("").sections == []


def post_analysis(client, job_description="Python FastAPI"):
    return client.post(
        "/resume/analyze",
        files={"file": ("resume.pdf", b"mock PDF", "application/pdf")},
        data={"job_description": job_description},
    )


@pytest.mark.parametrize(
    ("text", "score", "matched", "missing", "sections"),
    [
        ("Experience\nPython\n", 50.0, ["python"], ["fastapi"],
         [{"section_name": "experience", "matched_skills": ["python"]}]),
        ("Experience\nTechnical writing\n", 0.0, [], ["fastapi", "python"], []),
    ],
)
def test_analysis_serializes_ats_matches_and_evidence_separately(
    client, monkeypatch, caplog, text, score, matched, missing, sections
):
    text += "PRIVATE_RESUME_MARKER\n"
    monkeypatch.setattr(resume, "extract_text_from_pdf_bytes", lambda _: (text, 1))
    result = post_analysis(client)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    data = result.json()
    assert data["sections"] == sections
    assert data["match_score"] == score
    assert data["matching_keywords"] == matched
    assert data["missing_keywords"] == missing
    assert data["statistics"]["total_points_possible"] == 30
    assert data["resume_evidence"]["sections"] == [
        {"id": "section-1", "label": "experience", "text": text},
    ]
    assert "PRIVATE_RESUME_MARKER" not in caplog.text


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("a" * 15, 200),
        ("a" * 16, 200),
        ("a" * 17, 413),
        ("é" * 8, 200),
        ("é" * 8 + "a", 413),
    ],
)
def test_extracted_resume_limit_uses_utf8_bytes(client, monkeypatch, text, status):
    monkeypatch.setattr(resume.settings, "RESUME_EXTRACTED_TEXT_MAX_BYTES", 16)
    monkeypatch.setattr(resume, "extract_text_from_pdf_bytes", lambda _: (text, 1))
    segment = Mock(wraps=resume.extract_resume_evidence)
    score = Mock(wraps=resume.analyze_resume)
    monkeypatch.setattr(resume, "extract_resume_evidence", segment)
    monkeypatch.setattr(resume, "analyze_resume", score)

    result = post_analysis(client)
    assert result.status_code == status
    if status == 413:
        assert result.json() == {"detail": "Extracted resume text exceeds the 16-byte UTF-8 limit."}
        segment.assert_not_called()
        score.assert_not_called()
    else:
        assert result.json()["resume_evidence"]["sections"][0]["text"] == text


@pytest.mark.parametrize("text", ["", " \r\n\t"])
def test_analysis_rejects_empty_extraction(client, monkeypatch, text):
    monkeypatch.setattr(resume, "extract_text_from_pdf_bytes", lambda _: (text, 1))
    result = post_analysis(client)
    assert result.status_code == 400
    assert result.json() == {"detail": "Could not extract text from PDF"}


@pytest.mark.parametrize(
    ("error_type", "status", "detail"),
    [
        (PdfminerException, 400, "Could not extract text from PDF"),
        (RuntimeError, 500, "PDF extraction failed unexpectedly."),
    ],
)
def test_analysis_does_not_expose_pdf_parser_errors(
    client, monkeypatch, caplog, error_type, status, detail
):
    marker = "PRIVATE_RESUME_MARKER"

    def fail_open(*args, **kwargs):
        logging.getLogger("pdfminer.pdfinterp").debug("Operand %s", marker)
        logging.getLogger("pdfplumber.pdf").warning("Metadata %s", marker)
        raise error_type(marker)

    monkeypatch.setattr(pdf_service.pdfplumber, "open", fail_open)
    with caplog.at_level(logging.DEBUG):
        result = post_analysis(client)
    assert result.status_code == status
    assert result.json() == {"detail": detail}
    assert marker not in caplog.text
    if status == 500:
        assert "Unexpected failure during PDF extraction." in caplog.text
