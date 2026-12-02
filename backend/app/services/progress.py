from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.job import Job
from app.schemas.progress import ProcessingProgress, ProcessingStep, ProgressStepKey

ORDERED_DOCUMENT_STEPS: tuple[tuple[ProgressStepKey, str], ...] = (
    ("queued", "Upload & queue"),
    ("extract_text", "Extract PDF text"),
    ("ai_analysis", "AI analysis"),
    ("save_results", "Verify & save"),
)


def make_progress_payload(
    *,
    percent: int,
    current_step: ProgressStepKey,
    step_label: str,
    failed: bool = False,
) -> dict[str, Any]:
    clamped = max(0, min(100, int(percent)))
    step_index = next(
        (idx for idx, (key, _) in enumerate(ORDERED_DOCUMENT_STEPS) if key == current_step),
        0,
    )
    steps: list[dict[str, str]] = []
    for idx, (key, label) in enumerate(ORDERED_DOCUMENT_STEPS):
        if idx < step_index:
            status = "done"
        elif idx == step_index:
            status = "failed" if failed else "in_progress"
        else:
            status = "pending"
        steps.append({"key": key, "label": label, "status": status})

    return {
        "percent": clamped,
        "current_step": "failed" if failed else current_step,
        "step_label": step_label,
        "steps": steps,
    }


def update_job_progress(
    session: Session,
    job_id: UUID,
    *,
    percent: int,
    current_step: ProgressStepKey,
    step_label: str,
    commit: bool = True,
) -> None:
    job = session.get(Job, job_id)
    if job is None or job.status != "processing":
        return
    job.result = make_progress_payload(
        percent=percent,
        current_step=current_step,
        step_label=step_label,
    )
    session.flush()
    if commit:
        session.commit()


def is_job_cancelled(session: Session, job_id: UUID) -> bool:
    session.expire_all()
    job = session.get(Job, job_id)
    return job is None or job.status == "failed" or job.error_code == "cancelled_by_user"


def cancel_document_job(
    session: Session,
    *,
    document: Any,
    latest_run: Any | None,
) -> None:
    now = datetime.now(UTC)
    if document.current_job_id is not None:
        job = session.get(Job, document.current_job_id)
        if job is not None and job.status in ("pending", "processing"):
            raw_percent = (
                int(job.result.get("percent", 12))
                if isinstance(job.result, dict) and "percent" in job.result
                else 12
            )
            raw_step = (
                job.result.get("current_step", "extract_text")
                if isinstance(job.result, dict)
                else "extract_text"
            )
            if raw_step not in ("queued", "extract_text", "ai_analysis", "save_results"):
                raw_step = "extract_text"
            job.status = "failed"
            job.error_code = "cancelled_by_user"
            job.completed_at = now
            job.result = make_progress_payload(
                percent=raw_percent,
                current_step=raw_step,
                step_label="Cancelled by user",
                failed=True,
            )

    if latest_run is not None and latest_run.status == "processing":
        latest_run.status = "failed"
        latest_run.error_code = "cancelled_by_user"
        latest_run.error_message = "Processing cancelled by user."
        latest_run.completed_at = now

    document.extraction_status = "failed"
    document.extraction_error = "Processing cancelled by user."
    session.commit()


def build_document_progress(
    extraction_status: str,
    job: Job | None,
    page_count: int | None,
) -> ProcessingProgress:
    if extraction_status == "completed":
        label = (
            f"Completed ({page_count} pages)"
            if page_count is not None
            else "Processing complete"
        )
        return ProcessingProgress(
            percent=100,
            current_step="completed",
            step_label=label,
            steps=[
                ProcessingStep(key=key, label=step_name, status="done")
                for key, step_name in ORDERED_DOCUMENT_STEPS
            ],
        )

    if extraction_status == "needs_ocr":
        return ProcessingProgress(
            percent=100,
            current_step="needs_ocr",
            step_label="Local OCR could not read this PDF",
            steps=[
                ProcessingStep(key="queued", label="Upload & queue", status="done"),
                ProcessingStep(key="extract_text", label="Extract PDF text", status="failed"),
                ProcessingStep(key="ai_analysis", label="AI analysis", status="pending"),
                ProcessingStep(key="save_results", label="Verify & save", status="pending"),
            ],
        )

    raw_progress = job.result if (job is not None and isinstance(job.result, dict)) else None
    if raw_progress and "percent" in raw_progress and "steps" in raw_progress:
        steps = [ProcessingStep.model_validate(s) for s in raw_progress["steps"]]
        if extraction_status == "failed":
            steps = [
                ProcessingStep(
                    key=step.key,
                    label=step.label,
                    status="failed" if step.status == "in_progress" else step.status,
                )
                for step in steps
            ]
            return ProcessingProgress(
                percent=int(raw_progress["percent"]),
                current_step="failed",
                step_label=str(raw_progress.get("step_label") or "Processing failed"),
                steps=steps,
            )
        return ProcessingProgress(
            percent=int(raw_progress["percent"]),
            current_step=raw_progress["current_step"],
            step_label=str(raw_progress["step_label"]),
            steps=steps,
        )

    if extraction_status == "failed":
        payload = make_progress_payload(
            percent=0,
            current_step="queued",
            step_label="Processing failed",
            failed=True,
        )
        return ProcessingProgress.model_validate(payload)

    if extraction_status == "pending":
        payload = make_progress_payload(
            percent=5,
            current_step="queued",
            step_label="Queued for background processing",
        )
        return ProcessingProgress.model_validate(payload)

    payload = make_progress_payload(
        percent=12,
        current_step="extract_text",
        step_label="Starting document processing...",
    )
    return ProcessingProgress.model_validate(payload)
