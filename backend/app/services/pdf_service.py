import io
import logging

import pdfplumber
from pdfminer.pdfexceptions import PDFException
from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException


class ResumeExtractionError(Exception):
    """A PDF extraction failure with a message safe to expose."""


class UnexpectedResumeExtractionError(ResumeExtractionError):
    """An internal parser failure with a redacted diagnostic."""


logger = logging.getLogger(__name__)
for namespace in ("pdfminer", "pdfplumber"):
    # Parser diagnostics can contain raw operands, text, or metadata.
    parser_logger = logging.getLogger(namespace)
    parser_logger.setLevel(logging.CRITICAL + 1)
    parser_logger.addHandler(logging.NullHandler())
    parser_logger.propagate = False


def extract_text_from_pdf_bytes(file_bytes: bytes) -> tuple[str, int]:
    text = ""
    # Parse PDF directly from bytes in memory
    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            page_count = len(pdf.pages)
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
    except (MalformedPDFException, PDFException, PdfminerException, UnicodeError):
        raise ResumeExtractionError("Could not extract text from PDF") from None
    except Exception:
        # Unexpected parser failures may also include sensitive data. Preserve
        # the server-error classification without logging the raw traceback.
        logger.error("Unexpected failure during PDF extraction.")
        raise UnexpectedResumeExtractionError("PDF extraction failed unexpectedly.") from None
                
    return text, page_count
