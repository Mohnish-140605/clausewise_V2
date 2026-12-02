from pathlib import Path, PurePosixPath
from threading import Lock
from typing import Callable

import fitz


class TenderProcessingError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(detail)


_OCR_ENGINE = None
_OCR_LOCK = Lock()


def _get_ocr_engine():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        with _OCR_LOCK:
            if _OCR_ENGINE is None:
                try:
                    from rapidocr import RapidOCR
                except ImportError as exc:
                    raise TenderProcessingError(
                        "ocr_not_installed",
                        "Local OCR is unavailable. Install the backend OCR dependencies and restart.",
                    ) from exc
                _OCR_ENGINE = RapidOCR(
                    params={"EngineConfig.onnxruntime.intra_op_num_threads": 8}
                )
    return _OCR_ENGINE


def extract_pdf_pages(
    file_path: Path,
    *,
    max_pages: int,
    on_ocr_page: Callable[[int, int], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> list[str]:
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
        page_texts = [page.get_text("text") for page in document]
        pages_requiring_ocr = [
            page_number
            for page_number, text in enumerate(page_texts, start=1)
            if sum(character.isalnum() for character in text) < 80
        ]
        if not pages_requiring_ocr:
            return page_texts

        engine = _get_ocr_engine()
        with _OCR_LOCK:
            for processed, page_number in enumerate(pages_requiring_ocr, start=1):
                if should_cancel is not None and should_cancel():
                    raise TenderProcessingError(
                        "cancelled_by_user",
                        "Processing cancelled by user.",
                    )
                if on_ocr_page is not None:
                    on_ocr_page(processed, len(pages_requiring_ocr))
                pixmap = document[page_number - 1].get_pixmap(dpi=150, alpha=False)
                result = engine(pixmap.tobytes("png"), use_cls=False)
                recognized_lines = getattr(result, "txts", None) or ()
                if recognized_lines:
                    page_texts[page_number - 1] = "\n".join(recognized_lines)
        return page_texts
    except TenderProcessingError:
        raise
    except Exception as exc:
        raise TenderProcessingError(
            "pdf_extraction_failed",
            "Text could not be extracted from the PDF.",
        ) from exc
    finally:
        document.close()


def _extract_docx_pages(file_path: Path, *, max_pages: int) -> list[str]:
    try:
        from docx import Document as DocxDocument
    except ImportError as exc:
        raise TenderProcessingError(
            "docx_not_installed",
            "DOCX support requires python-docx.",
        ) from exc
    try:
        doc = DocxDocument(str(file_path))
    except Exception as exc:
        raise TenderProcessingError(
            "invalid_docx",
            "The uploaded file could not be read as a valid DOCX document.",
        ) from exc

    blocks: list[str] = []
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if text:
            blocks.append(text)
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            if any(cells):
                blocks.append(" | ".join(cells))

    if not blocks:
        raise TenderProcessingError("empty_document", "The DOCX document contains no text.")

    pages: list[str] = []
    current_lines: list[str] = []
    current_len = 0
    for block in blocks:
        if current_lines and current_len + len(block) > 3500:
            pages.append("\n".join(current_lines))
            current_lines = [block]
            current_len = len(block)
        else:
            current_lines.append(block)
            current_len += len(block) + 1
    if current_lines:
        pages.append("\n".join(current_lines))
    if len(pages) > max_pages:
        raise TenderProcessingError(
            "page_limit_exceeded",
            f"The document has more than the supported {max_pages} pages.",
        )
    return pages


def _extract_xlsx_pages(file_path: Path, *, max_pages: int) -> list[str]:
    try:
        import openpyxl
    except ImportError as exc:
        raise TenderProcessingError(
            "xlsx_not_installed",
            "XLSX support requires openpyxl.",
        ) from exc
    try:
        workbook = openpyxl.load_workbook(filename=str(file_path), read_only=True, data_only=True)
    except Exception as exc:
        raise TenderProcessingError(
            "invalid_xlsx",
            "The uploaded file could not be read as a valid XLSX workbook.",
        ) from exc

    pages: list[str] = []
    try:
        for sheet in workbook.worksheets:
            lines: list[str] = [f"Sheet: {sheet.title}"]
            for row in sheet.iter_rows(values_only=True):
                cells = [str(cell).strip() if cell is not None else "" for cell in row]
                if any(cells):
                    lines.append(" | ".join(cells))
            if len(lines) > 1:
                pages.append("\n".join(lines))
    finally:
        workbook.close()

    if not pages:
        raise TenderProcessingError("empty_document", "The XLSX workbook contains no data.")
    if len(pages) > max_pages:
        raise TenderProcessingError(
            "page_limit_exceeded",
            f"The workbook has more than the supported {max_pages} sheets/pages.",
        )
    return pages


def extract_document_pages(
    file_path: Path,
    *,
    max_pages: int,
    original_filename: str | None = None,
    content_type: str | None = None,
    on_ocr_page: Callable[[int, int], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> list[str]:
    suffix = PurePosixPath(original_filename).suffix.lower() if original_filename else file_path.suffix.lower()
    if suffix == ".docx" or (
        content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ):
        return _extract_docx_pages(file_path, max_pages=max_pages)
    if suffix == ".xlsx" or (
        content_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ):
        return _extract_xlsx_pages(file_path, max_pages=max_pages)
    return extract_pdf_pages(
        file_path,
        max_pages=max_pages,
        on_ocr_page=on_ocr_page,
        should_cancel=should_cancel,
    )
