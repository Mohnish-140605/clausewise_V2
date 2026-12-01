from pathlib import Path

import fitz


class TenderProcessingError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(detail)


def extract_pdf_pages(file_path: Path, *, max_pages: int) -> list[str]:
    try:
        document = fitz.open(file_path)
    except Exception as exc:
        raise TenderProcessingError(
            "invalid_pdf",
            "The uploaded file could not be read as a valid PDF.",
        ) from exc

    try:
        if document.is_encrypted:
            raise TenderProcessingError(
                "encrypted_pdf",
                "Encrypted PDFs are not supported. Upload an unlocked PDF.",
            )
        if document.page_count == 0:
            raise TenderProcessingError("empty_pdf", "The PDF contains no pages.")
        if document.page_count > max_pages:
            raise TenderProcessingError(
                "page_limit_exceeded",
                f"The PDF has more than the supported {max_pages} pages.",
            )
        return [page.get_text("text") for page in document]
    except TenderProcessingError:
        raise
    except Exception as exc:
        raise TenderProcessingError(
            "pdf_extraction_failed",
            "Text could not be extracted from the PDF.",
        ) from exc
    finally:
        document.close()
