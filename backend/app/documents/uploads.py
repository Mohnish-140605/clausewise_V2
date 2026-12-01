from pathlib import PurePosixPath

from fastapi import UploadFile

from app.core.errors import ApplicationError


def safe_display_filename(filename: str | None) -> str:
    if not filename:
        raise ApplicationError(422, "invalid_filename", "Invalid upload", "A PDF filename is required.")
    basename = PurePosixPath(filename.replace("\\", "/")).name
    if not basename or basename in (".", ".."):
        raise ApplicationError(
            422,
            "invalid_filename",
            "Invalid upload",
            "A valid PDF filename is required.",
        )
    return basename[:255]


async def read_validated_pdf(
    file: UploadFile,
    filename: str,
    *,
    max_bytes: int,
    document_label: str,
) -> bytes:
    if PurePosixPath(filename).suffix.lower() != ".pdf":
        raise ApplicationError(
            415,
            "unsupported_document_type",
            "Unsupported media type",
            f"Only PDF {document_label} are accepted.",
        )
    if file.content_type not in (None, "", "application/pdf", "application/octet-stream"):
        raise ApplicationError(
            415,
            "unsupported_document_type",
            "Unsupported media type",
            "The uploaded file must have PDF content type.",
        )
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise ApplicationError(
            413,
            "document_too_large",
            "Payload too large",
            f"The PDF must not exceed {max_bytes} bytes.",
        )
    if b"%PDF-" not in content[:1024]:
        raise ApplicationError(
            415,
            "unsupported_document_type",
            "Unsupported media type",
            "The uploaded file does not have a PDF signature.",
        )
    return content
