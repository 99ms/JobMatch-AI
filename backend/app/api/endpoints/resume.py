from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Response
from starlette.concurrency import run_in_threadpool
from app.api.validation import PrivateInputRoute
from app.core.config import settings
from app.schemas.resume import AnalysisResponse
from app.services.pdf_service import (
    ResumeExtractionError,
    UnexpectedResumeExtractionError,
    extract_text_from_pdf_bytes,
)
from app.services.analysis_service import analyze_resume
from app.services.section_service import extract_resume_evidence

router = APIRouter(
    prefix="/resume",
    tags=["Resume"],
    route_class=PrivateInputRoute,
)

@router.get("/health")
def health():
    return {"status": "Resume route working!"}

@router.post("/analyze", response_model=AnalysisResponse)
async def process_resume(
    response: Response,
    file: UploadFile = File(...),
    job_description: str = Form(...)
):
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")
    
    file_bytes = await file.read()
    
    try:
        text, _ = await run_in_threadpool(extract_text_from_pdf_bytes, file_bytes)
        extracted_bytes = len(text.encode("utf-8"))
    except UnexpectedResumeExtractionError:
        raise HTTPException(status_code=500, detail="PDF extraction failed unexpectedly.") from None
    except (ResumeExtractionError, UnicodeError):
        raise HTTPException(status_code=400, detail="Could not extract text from PDF") from None

    limit = settings.RESUME_EXTRACTED_TEXT_MAX_BYTES
    if extracted_bytes > limit:
        raise HTTPException(
            status_code=413,
            detail=f"Extracted resume text exceeds the {limit}-byte UTF-8 limit.",
        )
    
    if not text.strip():
        raise HTTPException(status_code=400, detail="Could not extract text from PDF")

    analysis = analyze_resume(
        resume_text=text,
        job_description=job_description
    )

    response.headers["Cache-Control"] = "no-store"
    return AnalysisResponse(
        filename=file.filename,
        **analysis,
        resume_evidence=extract_resume_evidence(text),
    )
