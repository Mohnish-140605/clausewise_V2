from fastapi import Request
from fastapi.responses import JSONResponse


class ApplicationError(Exception):
    def __init__(self, status_code: int, code: str, title: str, detail: str) -> None:
        self.status_code = status_code
        self.code = code
        self.title = title
        self.detail = detail
        super().__init__(detail)


def problem_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    title: str,
    detail: str,
    errors: list[dict[str, str]] | None = None,
) -> JSONResponse:
    content = {
        "type": "about:blank",
        "title": title,
        "status": status_code,
        "detail": detail,
        "code": code,
        "trace_id": getattr(request.state, "trace_id", "unknown"),
    }
    if errors:
        content["errors"] = errors
    return JSONResponse(
        status_code=status_code,
        media_type="application/problem+json",
        content=content,
    )
