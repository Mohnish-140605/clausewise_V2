import hashlib
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_company_reviewer
from app.core.config import settings
from app.core.errors import ApplicationError
from app.documents.pdf import TenderProcessingError
from app.documents.uploads import read_validated_document, safe_display_filename
from app.models.company_evidence import CompanyDocument, CompanyEvidence
from app.models.job import Job
from app.repositories.company_evidence import CompanyEvidenceRepository
from app.schemas.company_evidence import (
    CompanyDocumentRead,
    CompanyEvidenceEdit,
    CompanyEvidenceRead,
    CompanyEvidenceReview,
)
from app.services.company import CompanyService
from app.services.company_evidence import (
    COMPANY_EVIDENCE_JOB_TYPE,
    CompanyEvidenceReviewService,
    run_company_evidence_job,
)
from app.services.jobs import JobService
from app.services.progress import build_document_progress, cancel_document_job
from app.storage.company_documents import CompanyDocumentStorage
from app.workflows.tender_compliance import (
    resume_workflows_for_job,
    resume_workflows_for_review,
)

router = APIRouter(prefix="/companies/{company_id}", tags=["company evidence"])


@router.get("/documents", response_model=list[CompanyDocumentRead])
def list_company_documents(
    company_id: UUID,
    session: Session = Depends(get_session),
) -> list[CompanyDocumentRead]:
    CompanyService(session).get_company(company_id)
    repository = CompanyEvidenceRepository(session, company_id)
    return [
        _document_response(session, repository, document)
        for document in repository.list_documents()
    ]


@router.post(
    "/documents",
    response_model=CompanyDocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_company_document(
    company_id: UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> CompanyDocumentRead:
    CompanyService(session).get_company(company_id)
    filename = safe_display_filename(file.filename)
    content, detected_content_type = await read_validated_document(
        file,
        filename,
        max_bytes=settings.tender_upload_max_bytes,
        document_label="company evidence documents",
    )

    document_id = uuid4()
    storage = CompanyDocumentStorage(settings.company_document_storage_dir)
    storage_key = storage.save(company_id, document_id, content)
    document = CompanyDocument(
        id=document_id,
        company_id=company_id,
        original_filename=filename,
        storage_key=storage_key,
        sha256=hashlib.sha256(content).hexdigest(),
        size_bytes=len(content),
        content_type=detected_content_type,
        extraction_status="pending",
    )
    try:
        session.add(document)
        session.flush()
        job = JobService(session, company_id).enqueue(
            job_type=COMPANY_EVIDENCE_JOB_TYPE,
            payload={"document_id": str(document_id)},
            idempotency_key=f"company-evidence:{document_id}",
        )
        document.current_job_id = job.id
        session.commit()
        session.refresh(document)
    except IntegrityError as exc:
        session.rollback()
        storage.delete(storage_key)
        raise ApplicationError(
            409,
            "company_document_conflict",
            "Conflict",
            "The company document could not be stored because of a conflicting record.",
        ) from exc
    except Exception:
        session.rollback()
        storage.delete(storage_key)
        raise

    background_tasks.add_task(
        run_company_evidence_job,
        session_factory=request.app.state.session_factory,
        company_id=company_id,
        document_id=document_id,
        job_id=job.id,
        storage=storage,
        agent=request.app.state.company_evidence_agent,
        max_pages=settings.tender_pdf_max_pages,
    )
    background_tasks.add_task(
        resume_workflows_for_job,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        job.id,
    )
    return _document_response(
        session,
        CompanyEvidenceRepository(session, company_id),
        document,
    )


@router.get("/documents/{document_id}", response_model=CompanyDocumentRead)
def get_company_document(
    company_id: UUID,
    document_id: UUID,
    session: Session = Depends(get_session),
) -> CompanyDocumentRead:
    document = _require_document(session, company_id, document_id)
    repository = CompanyEvidenceRepository(session, company_id)
    return _document_response(session, repository, document)


@router.get("/documents/{document_id}/file")
def get_company_document_file(
    company_id: UUID,
    document_id: UUID,
    session: Session = Depends(get_session),
) -> FileResponse:
    document = _require_document(session, company_id, document_id)
    storage = CompanyDocumentStorage(settings.company_document_storage_dir)
    return FileResponse(
        storage.path_for(document.storage_key),
        media_type="application/pdf",
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_company_document(
    company_id: UUID,
    document_id: UUID,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> Response:
    repository = CompanyEvidenceRepository(session, company_id)
    document = repository.get_document(document_id)
    if document is None:
        raise ApplicationError(
            404,
            "company_document_not_found",
            "Not found",
            "Company document not found.",
        )
    if document.extraction_status in ("pending", "processing"):
        cancel_document_job(
            session,
            document=document,
            latest_run=repository.latest_run(document.id),
        )
    storage_key = document.storage_key
    session.delete(document)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ApplicationError(
            409,
            "company_document_in_use",
            "Document cannot be deleted",
            "This document is referenced by existing compliance history and cannot be deleted.",
        ) from exc
    CompanyDocumentStorage(settings.company_document_storage_dir).delete(storage_key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/documents/{document_id}/retry",
    response_model=CompanyDocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_company_document(
    company_id: UUID,
    document_id: UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> CompanyDocumentRead:
    repository = CompanyEvidenceRepository(session, company_id)
    document = repository.get_document(document_id)
    if document is None:
        raise ApplicationError(
            404,
            "company_document_not_found",
            "Not found",
            "Company document not found.",
        )
    if document.extraction_status in ("pending", "processing"):
        return _document_response(session, repository, document)
    if document.extraction_status != "failed":
        raise ApplicationError(
            409,
            "company_document_not_retryable",
            "Conflict",
            "Only failed company document processing can be retried. "
            "Documents requiring OCR need a searchable PDF.",
        )

    job = JobService(session, company_id).enqueue(
        job_type=COMPANY_EVIDENCE_JOB_TYPE,
        payload={"document_id": str(document_id)},
        idempotency_key=f"company-evidence:{document_id}:retry:{uuid4()}",
    )
    document.current_job_id = job.id
    document.extraction_status = "pending"
    document.extraction_error = None
    session.commit()
    session.refresh(document)
    storage = CompanyDocumentStorage(settings.company_document_storage_dir)
    background_tasks.add_task(
        run_company_evidence_job,
        session_factory=request.app.state.session_factory,
        company_id=company_id,
        document_id=document_id,
        job_id=job.id,
        storage=storage,
        agent=request.app.state.company_evidence_agent,
        max_pages=settings.tender_pdf_max_pages,
    )
    background_tasks.add_task(
        resume_workflows_for_job,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        job.id,
    )
    return _document_response(session, repository, document)


@router.get("/evidence", response_model=list[CompanyEvidenceRead])
def list_company_evidence(
    company_id: UUID,
    document_id: UUID | None = None,
    review_status: str | None = Query(
        default=None,
        pattern="^(pending|approved|rejected)$",
    ),
    session: Session = Depends(get_session),
) -> list[CompanyEvidenceRead]:
    CompanyService(session).get_company(company_id)
    repository = CompanyEvidenceRepository(session, company_id)
    if document_id is not None and repository.get_document(document_id) is None:
        raise ApplicationError(
            404,
            "company_document_not_found",
            "Not found",
            "Company document not found.",
        )
    return [
        _evidence_response(evidence, source_document)
        for evidence, source_document in repository.list_evidence(
            document_id=document_id,
            review_status=review_status,
        )
    ]


@router.get("/verified-evidence", response_model=list[CompanyEvidenceRead])
def list_verified_company_evidence(
    company_id: UUID,
    session: Session = Depends(get_session),
) -> list[CompanyEvidenceRead]:
    CompanyService(session).get_company(company_id)
    repository = CompanyEvidenceRepository(session, company_id)
    return [
        _evidence_response(evidence, source_document)
        for evidence, source_document in repository.list_evidence(review_status="approved")
    ]


@router.patch("/evidence/{evidence_id}", response_model=CompanyEvidenceRead)
def edit_company_evidence(
    company_id: UUID,
    evidence_id: UUID,
    data: CompanyEvidenceEdit,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> CompanyEvidenceRead:
    evidence = CompanyEvidenceReviewService(session, company_id).edit(evidence_id, data)
    session.commit()
    return _evidence_response_with_source(session, company_id, evidence)


@router.post(
    "/evidence/{evidence_id}/review",
    response_model=CompanyEvidenceRead,
)
def review_company_evidence(
    company_id: UUID,
    evidence_id: UUID,
    data: CompanyEvidenceReview,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> CompanyEvidenceRead:
    evidence = CompanyEvidenceReviewService(session, company_id).review(evidence_id, data)
    session.commit()
    background_tasks.add_task(
        resume_workflows_for_review,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        company_id,
        document_id=evidence.document_id,
        decision=data.decision,
    )
    return _evidence_response_with_source(session, company_id, evidence)


def _require_document(session: Session, company_id: UUID, document_id: UUID) -> CompanyDocument:
    document = CompanyEvidenceRepository(session, company_id).get_document(document_id)
    if document is None:
        raise ApplicationError(
            404,
            "company_document_not_found",
            "Not found",
            "Company document not found.",
        )
    return document


def _document_response(
    session: Session,
    repository: CompanyEvidenceRepository,
    document: CompanyDocument,
) -> CompanyDocumentRead:
    job = session.scalar(
        select(Job).where(
            Job.id == document.current_job_id,
            Job.company_id == repository.company_id,
        )
    ) if document.current_job_id else None
    latest_run = repository.latest_run(document.id)
    response = CompanyDocumentRead.model_validate(document)
    return response.model_copy(
        update={
            "job_status": job.status if job else None,
            "progress": build_document_progress(
                document.extraction_status, job, document.page_count
            ),
            "latest_run": latest_run,
        }
    )


def _evidence_response(
    evidence: CompanyEvidence,
    source_document: str,
) -> CompanyEvidenceRead:
    return CompanyEvidenceRead(
        id=evidence.id,
        company_id=evidence.company_id,
        document_id=evidence.document_id,
        run_id=evidence.run_id,
        category=evidence.category,
        extracted_value=evidence.extracted_value,
        financial_year=evidence.financial_year,
        validity_period=evidence.validity_period,
        source_wording=evidence.source_wording,
        source_page=evidence.source_page,
        extraction_status=evidence.extraction_status,
        reviewed_value=evidence.reviewed_value,
        review_status=evidence.review_status,
        reviewed_at=evidence.reviewed_at,
        source_document=source_document,
        effective_value=(
            evidence.reviewed_value or evidence.extracted_value
            if evidence.review_status == "approved"
            else None
        ),
        created_at=evidence.created_at,
    )


def _evidence_response_with_source(
    session: Session,
    company_id: UUID,
    evidence: CompanyEvidence,
) -> CompanyEvidenceRead:
    repository = CompanyEvidenceRepository(session, company_id)
    rows = repository.list_evidence(document_id=evidence.document_id)
    for candidate, source_document in rows:
        if candidate.id == evidence.id:
            return _evidence_response(candidate, source_document)
    raise ApplicationError(
        404,
        "company_evidence_not_found",
        "Not found",
        "Company evidence was not found.",
    )
