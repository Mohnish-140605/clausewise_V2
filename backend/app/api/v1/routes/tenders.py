import hashlib
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_company_reviewer
from app.core.config import settings
from app.core.errors import ApplicationError
from app.agents.corrigendum_analysis import source_text_supports_requirement
from app.documents.pdf import TenderProcessingError, extract_pdf_pages
from app.documents.uploads import read_validated_document, safe_display_filename
from app.models.job import Job
from app.models.tender import TenderDocument, TenderRequirement, TenderRequirementChange
from app.repositories.tenders import TenderRepository
from app.services.progress import build_document_progress, cancel_document_job
from app.schemas.tender import (
    TenderAnalysisRunRead,
    TenderCreate,
    TenderDocumentRead,
    TenderRead,
    TenderRequirementEdit,
    LatestTenderRequirementRead,
    TenderRequirementRead,
    TenderRequirementChangeEdit,
    TenderRequirementChangeRead,
    TenderRequirementChangeReview,
    TenderRequirementCorrectionCreate,
    TenderNoRequirementsConfirmation,
    TenderRequirementReview,
    TenderUpdate,
)
from app.schemas.workflow import CorrigendumNoChangeConfirmation
from app.services.jobs import JobService
from app.services.corrigenda import (
    CORRIGENDUM_ANALYSIS_JOB_TYPE,
    CorrigendumReviewService,
    run_corrigendum_analysis_job,
)
from app.services.requirement_versions import build_latest_approved_requirements
from app.services.tender_analysis import (
    TENDER_ANALYSIS_JOB_TYPE,
    run_tender_analysis_job,
)
from app.services.tenders import TenderService
from app.storage.tender_documents import TenderDocumentStorage
from app.workflows.tender_compliance import (
    resume_workflows_for_job,
    resume_workflows_for_review,
)

router = APIRouter(prefix="/companies/{company_id}/tenders", tags=["tenders"])


@router.get("", response_model=list[TenderRead])
def list_tenders(
    company_id: UUID,
    session: Session = Depends(get_session),
) -> list[TenderRead]:
    return TenderService(session, company_id).list_tenders()


@router.post("", response_model=TenderRead, status_code=status.HTTP_201_CREATED)
def create_tender(
    company_id: UUID,
    data: TenderCreate,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderRead:
    tender = TenderService(session, company_id).create_tender(data)
    session.commit()
    session.refresh(tender)
    return tender


@router.get("/{tender_id}", response_model=TenderRead)
def get_tender(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
) -> TenderRead:
    return TenderService(session, company_id).get_tender(tender_id)


@router.patch("/{tender_id}", response_model=TenderRead)
def update_tender(
    company_id: UUID,
    tender_id: UUID,
    data: TenderUpdate,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderRead:
    tender = TenderService(session, company_id).update_tender(tender_id, data)
    session.commit()
    session.refresh(tender)
    return tender


@router.get("/{tender_id}/documents", response_model=list[TenderDocumentRead])
def list_tender_documents(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
) -> list[TenderDocumentRead]:
    service = TenderService(session, company_id)
    service.get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    return [
        _document_response(session, repository, document)
        for document in repository.list_documents(tender_id)
    ]


@router.post(
    "/{tender_id}/documents",
    response_model=TenderDocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_original_tender(
    company_id: UUID,
    tender_id: UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderDocumentRead:
    service = TenderService(session, company_id)
    service.get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    if repository.get_document_by_tender(tender_id) is not None:
        raise ApplicationError(
            409,
            "original_tender_already_uploaded",
            "Conflict",
            "An original tender PDF is already stored for this tender.",
        )

    filename = safe_display_filename(file.filename)
    content, detected_content_type = await read_validated_document(
        file,
        filename,
        max_bytes=settings.tender_upload_max_bytes,
        document_label="tender documents",
    )

    document_id = uuid4()
    storage = TenderDocumentStorage(settings.tender_document_storage_dir)
    storage_key = storage.save(company_id, tender_id, document_id, content)
    document = TenderDocument(
        id=document_id,
        company_id=company_id,
        tender_id=tender_id,
        document_kind="original",
        sequence_number=0,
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
            job_type=TENDER_ANALYSIS_JOB_TYPE,
            payload={
                "tender_id": str(tender_id),
                "document_id": str(document_id),
            },
            idempotency_key=f"tender-analysis:{document_id}",
        )
        document.current_job_id = job.id
        session.commit()
        session.refresh(document)
    except IntegrityError as exc:
        session.rollback()
        storage.delete(storage_key)
        raise ApplicationError(
            409,
            "original_tender_already_uploaded",
            "Conflict",
            "An original tender PDF is already stored for this tender.",
        ) from exc
    except Exception:
        session.rollback()
        storage.delete(storage_key)
        raise

    background_tasks.add_task(
        run_tender_analysis_job,
        session_factory=request.app.state.session_factory,
        company_id=company_id,
        tender_id=tender_id,
        document_id=document_id,
        job_id=job.id,
        storage=storage,
        max_pages=settings.tender_pdf_max_pages,
        agent=request.app.state.tender_analysis_agent,
    )
    background_tasks.add_task(
        resume_workflows_for_job,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        job.id,
    )
    return _document_response(session, repository, document)


@router.get("/{tender_id}/corrigenda", response_model=list[TenderDocumentRead])
def list_corrigenda(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
) -> list[TenderDocumentRead]:
    TenderService(session, company_id).get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    return [
        _document_response(session, repository, document)
        for document in repository.list_documents(tender_id)
        if document.document_kind == "corrigendum"
    ]


@router.post(
    "/{tender_id}/corrigenda",
    response_model=TenderDocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_corrigendum(
    company_id: UUID,
    tender_id: UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderDocumentRead:
    TenderService(session, company_id).get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    original_document = repository.get_document_by_tender(tender_id)
    if original_document is None or original_document.extraction_status != "completed":
        raise ApplicationError(
            409,
            "original_tender_not_ready",
            "Conflict",
            "Process a searchable original tender PDF before uploading corrigenda.",
        )
    if not build_latest_approved_requirements(repository, tender_id):
        raise ApplicationError(
            409,
            "no_approved_baseline",
            "Conflict",
            "Approve at least one original tender requirement before uploading a corrigendum.",
        )
    filename = safe_display_filename(file.filename)
    content, detected_content_type = await read_validated_document(
        file,
        filename,
        max_bytes=settings.tender_upload_max_bytes,
        document_label="tender documents",
    )
    document_id = uuid4()
    storage = TenderDocumentStorage(settings.tender_document_storage_dir)
    storage_key = storage.save(company_id, tender_id, document_id, content)
    document = TenderDocument(
        id=document_id,
        company_id=company_id,
        tender_id=tender_id,
        document_kind="corrigendum",
        sequence_number=repository.next_corrigendum_sequence(tender_id),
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
            job_type=CORRIGENDUM_ANALYSIS_JOB_TYPE,
            payload={
                "tender_id": str(tender_id),
                "document_id": str(document_id),
            },
            idempotency_key=f"corrigendum-analysis:{document_id}",
        )
        document.current_job_id = job.id
        session.commit()
        session.refresh(document)
    except IntegrityError as exc:
        session.rollback()
        storage.delete(storage_key)
        raise ApplicationError(
            409,
            "corrigendum_sequence_conflict",
            "Conflict",
            "Another corrigendum was uploaded at the same time. Retry the upload.",
        ) from exc
    except Exception:
        session.rollback()
        storage.delete(storage_key)
        raise

    background_tasks.add_task(
        run_corrigendum_analysis_job,
        session_factory=request.app.state.session_factory,
        company_id=company_id,
        tender_id=tender_id,
        document_id=document_id,
        job_id=job.id,
        storage=storage,
        max_pages=settings.tender_pdf_max_pages,
        agent=request.app.state.corrigendum_analysis_agent,
    )
    background_tasks.add_task(
        resume_workflows_for_job,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        job.id,
    )
    return _document_response(session, repository, document)


@router.post(
    "/{tender_id}/corrigenda/{document_id}/retry",
    response_model=TenderDocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_corrigendum_analysis(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderDocumentRead:
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None or document.document_kind != "corrigendum":
        raise ApplicationError(
            404,
            "corrigendum_not_found",
            "Not found",
            "Corrigendum document not found.",
        )
    if document.extraction_status in ("pending", "processing"):
        return _document_response(session, repository, document)
    if document.extraction_status != "failed":
        raise ApplicationError(
            409,
            "corrigendum_not_retryable",
            "Conflict",
            "Only failed corrigendum processing can be retried. OCR-required documents need searchable PDFs.",
        )

    job = JobService(session, company_id).enqueue(
        job_type=CORRIGENDUM_ANALYSIS_JOB_TYPE,
        payload={
            "tender_id": str(tender_id),
            "document_id": str(document_id),
        },
        idempotency_key=f"corrigendum-analysis:{document_id}:retry:{uuid4()}",
    )
    document.current_job_id = job.id
    document.extraction_status = "pending"
    document.extraction_error = None
    session.commit()
    session.refresh(document)
    background_tasks.add_task(
        run_corrigendum_analysis_job,
        session_factory=request.app.state.session_factory,
        company_id=company_id,
        tender_id=tender_id,
        document_id=document_id,
        job_id=job.id,
        storage=TenderDocumentStorage(settings.tender_document_storage_dir),
        max_pages=settings.tender_pdf_max_pages,
        agent=request.app.state.corrigendum_analysis_agent,
    )
    background_tasks.add_task(
        resume_workflows_for_job,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        job.id,
    )
    return _document_response(session, repository, document)


@router.get(
    "/{tender_id}/documents/{document_id}",
    response_model=TenderDocumentRead,
)
def get_tender_document(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    session: Session = Depends(get_session),
) -> TenderDocumentRead:
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None:
        raise ApplicationError(
            404,
            "tender_document_not_found",
            "Not found",
            "Tender document not found.",
        )
    return _document_response(session, repository, document)


@router.post(
    "/{tender_id}/documents/{document_id}/confirm-no-requirements",
    response_model=TenderDocumentRead,
)
def confirm_no_original_requirements(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    data: TenderNoRequirementsConfirmation,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderDocumentRead:
    TenderService(session, company_id).get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None or document.document_kind != "original":
        raise ApplicationError(
            404,
            "original_tender_not_found",
            "Not found",
            "Original tender document not found.",
        )
    analysis = repository.latest_analysis(document_id)
    if (
        document.extraction_status != "completed"
        or analysis is None
        or analysis.status != "completed"
    ):
        raise ApplicationError(
            409,
            "original_analysis_incomplete",
            "Conflict",
            "A completed original tender analysis is required before confirming no requirements.",
        )

    existing_requirement_id = session.scalar(
        select(TenderRequirement.id)
        .where(
            TenderRequirement.company_id == company_id,
            TenderRequirement.tender_id == tender_id,
            TenderRequirement.document_id == document_id,
        )
        .limit(1)
    )
    if existing_requirement_id is not None:
        raise ApplicationError(
            409,
            "original_requirements_exist",
            "Conflict",
            "A no-requirements confirmation is only available when no requirement candidates "
            "exist for this original document.",
        )

    if analysis.no_requirements_reviewed_at is None:
        analysis.no_requirements_reviewed_at = datetime.now(UTC)
        analysis.review_required = False
    session.commit()
    return _document_response(session, repository, document)


@router.get(
    "/{tender_id}/corrigenda/{document_id}/changes",
    response_model=list[TenderRequirementChangeRead],
)
def list_corrigendum_changes(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    session: Session = Depends(get_session),
) -> list[TenderRequirementChangeRead]:
    TenderService(session, company_id).get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None or document.document_kind != "corrigendum":
        raise ApplicationError(
            404,
            "corrigendum_not_found",
            "Not found",
            "Corrigendum document not found.",
        )
    return [
        _corrigendum_change_response(repository, change, document)
        for change in repository.latest_corrigendum_changes(tender_id, document_id)
    ]


@router.patch(
    "/{tender_id}/corrigenda/{document_id}/changes/{change_id}",
    response_model=TenderRequirementChangeRead,
)
def edit_corrigendum_change(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    change_id: UUID,
    data: TenderRequirementChangeEdit,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderRequirementChangeRead:
    TenderService(session, company_id).get_tender(tender_id)
    service = CorrigendumReviewService(session, company_id)
    change = service.edit_change(tender_id, document_id, change_id, data)
    session.commit()
    session.refresh(change)
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None:
        raise ApplicationError(404, "corrigendum_not_found", "Not found", "Corrigendum document not found.")
    return _corrigendum_change_response(repository, change, document)


@router.post(
    "/{tender_id}/corrigenda/{document_id}/changes/{change_id}/corrections",
    response_model=TenderRequirementChangeRead,
    status_code=status.HTTP_201_CREATED,
)
def create_corrigendum_change_correction(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    change_id: UUID,
    data: TenderRequirementCorrectionCreate,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderRequirementChangeRead:
    TenderService(session, company_id).get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None or document.document_kind != "corrigendum":
        raise ApplicationError(
            404,
            "corrigendum_not_found",
            "Not found",
            "Corrigendum document not found.",
        )
    try:
        page_texts = extract_pdf_pages(
            TenderDocumentStorage(settings.tender_document_storage_dir).path_for(
                document.storage_key
            ),
            max_pages=settings.tender_pdf_max_pages,
        )
    except TenderProcessingError as exc:
        raise ApplicationError(
            422,
            exc.code,
            "Source unavailable",
            exc.detail,
        ) from exc

    service = CorrigendumReviewService(session, company_id)
    change = service.create_correction(
        tender_id,
        document_id,
        change_id,
        data,
        page_texts,
    )
    session.commit()
    session.refresh(change)
    return _corrigendum_change_response(repository, change, document)


@router.post(
    "/{tender_id}/corrigenda/{document_id}/changes/{change_id}/review",
    response_model=TenderRequirementChangeRead,
)
def review_corrigendum_change(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    change_id: UUID,
    data: TenderRequirementChangeReview,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderRequirementChangeRead:
    TenderService(session, company_id).get_tender(tender_id)
    service = CorrigendumReviewService(session, company_id)
    change = service.review_change(tender_id, document_id, change_id, data)
    session.commit()
    session.refresh(change)
    background_tasks.add_task(
        resume_workflows_for_review,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        company_id,
        tender_id=tender_id,
        document_id=document_id,
        decision=data.decision,
    )
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None:
        raise ApplicationError(404, "corrigendum_not_found", "Not found", "Corrigendum document not found.")
    return _corrigendum_change_response(repository, change, document)


@router.post(
    "/{tender_id}/corrigenda/{document_id}/confirm-no-changes",
    response_model=TenderDocumentRead,
)
def confirm_corrigendum_no_changes(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    data: CorrigendumNoChangeConfirmation,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderDocumentRead:
    TenderService(session, company_id).get_tender(tender_id)
    CorrigendumReviewService(session, company_id).confirm_no_changes(
        tender_id,
        document_id,
    )
    session.commit()
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None:
        raise ApplicationError(
            404,
            "corrigendum_not_found",
            "Not found",
            "Corrigendum document not found.",
        )
    background_tasks.add_task(
        resume_workflows_for_review,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        company_id,
        tender_id=tender_id,
        document_id=document_id,
        decision="confirmed_no_changes",
    )
    return _document_response(session, repository, document)


@router.get(
    "/{tender_id}/requirement-history",
    response_model=list[TenderRequirementChangeRead],
)
def list_requirement_history(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
) -> list[TenderRequirementChangeRead]:
    TenderService(session, company_id).get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    history = repository.requirement_change_history(tender_id)
    return [
        _corrigendum_change_response(
            repository,
            change,
            repository.get_document(tender_id, change.corrigendum_document_id),
            source_document=source_document,
            original_source_document=original_source_document,
            sequence_number=sequence_number,
        )
        for (
            change,
            source_document,
            original_source_document,
            sequence_number,
        ) in history
    ]


@router.get(
    "/{tender_id}/latest-requirements",
    response_model=list[LatestTenderRequirementRead],
)
def list_latest_requirements(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
) -> list[LatestTenderRequirementRead]:
    service = TenderService(session, company_id)
    service.get_tender(tender_id)
    effective = build_latest_approved_requirements(
        TenderRepository(session, company_id),
        tender_id,
    )
    return [
        LatestTenderRequirementRead(
            version_id=item.approved.version_id,
            lineage_id=item.approved.lineage_id,
            category=item.approved.category,
            wording=item.approved.wording,
            source_document=item.source_document,
            source_page=item.approved.source_page,
            source_support_status=(
                "verified" if item.source_supported else "insufficient"
            ),
            version_number=item.version_number,
            last_change_type=item.last_change_type,
        )
        for item in effective
    ]


@router.delete("/{tender_id}/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_tender_document(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> Response:
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None:
        raise ApplicationError(
            404,
            "tender_document_not_found",
            "Not found",
            "Tender document not found.",
        )
    if document.extraction_status in ("pending", "processing"):
        cancel_document_job(
            session,
            document=document,
            latest_run=repository.latest_analysis(document.id),
        )
    storage_key = document.storage_key
    session.delete(document)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ApplicationError(
            409,
            "tender_document_in_use",
            "Document cannot be deleted",
            "This document is referenced by approved tender or corrigendum history and cannot be deleted.",
        ) from exc
    TenderDocumentStorage(settings.tender_document_storage_dir).delete(storage_key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{tender_id}/documents/{document_id}/retry",
    response_model=TenderDocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_tender_analysis(
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderDocumentRead:
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, document_id)
    if document is None:
        raise ApplicationError(
            404,
            "tender_document_not_found",
            "Not found",
            "Tender document not found.",
        )
    if document.extraction_status in ("pending", "processing"):
        return _document_response(session, repository, document)
    has_existing_requirements = session.scalar(
        select(TenderRequirement.id)
        .where(
            TenderRequirement.company_id == company_id,
            TenderRequirement.tender_id == tender_id,
            TenderRequirement.document_id == document_id,
        )
        .limit(1)
    )
    can_reanalyze_empty_original = (
        document.document_kind == "original"
        and document.extraction_status == "completed"
        and has_existing_requirements is None
    )
    if document.extraction_status != "failed" and not can_reanalyze_empty_original:
        raise ApplicationError(
            409,
            "tender_document_not_retryable",
            "Conflict",
            "Retry failed PDFs or reanalyze a completed original PDF with no extracted requirements. "
            "Documents requiring OCR need a searchable PDF.",
        )

    job = JobService(session, company_id).enqueue(
        job_type=TENDER_ANALYSIS_JOB_TYPE,
        payload={
            "tender_id": str(tender_id),
            "document_id": str(document_id),
        },
        idempotency_key=f"tender-analysis:{document_id}:retry:{uuid4()}",
    )
    document.current_job_id = job.id
    document.extraction_status = "pending"
    document.extraction_error = None
    session.commit()
    session.refresh(document)

    background_tasks.add_task(
        run_tender_analysis_job,
        session_factory=request.app.state.session_factory,
        company_id=company_id,
        tender_id=tender_id,
        document_id=document_id,
        job_id=job.id,
        storage=TenderDocumentStorage(settings.tender_document_storage_dir),
        max_pages=settings.tender_pdf_max_pages,
        agent=request.app.state.tender_analysis_agent,
    )
    background_tasks.add_task(
        resume_workflows_for_job,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        job.id,
    )
    return _document_response(session, repository, document)


@router.get("/{tender_id}/requirements", response_model=list[TenderRequirementRead])
def list_tender_requirements(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
) -> list[TenderRequirementRead]:
    service = TenderService(session, company_id)
    service.get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    return [
        _requirement_response(requirement, source_document)
        for requirement, source_document in repository.latest_requirements(tender_id)
    ]


@router.get(
    "/{tender_id}/verified-requirements",
    response_model=list[TenderRequirementRead],
)
def list_verified_tender_requirements(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
) -> list[TenderRequirementRead]:
    service = TenderService(session, company_id)
    service.get_tender(tender_id)
    repository = TenderRepository(session, company_id)
    return [
        _requirement_response(requirement, source_document)
        for requirement, source_document in repository.latest_requirements(
            tender_id,
            approved_only=True,
        )
    ]


@router.patch(
    "/{tender_id}/requirements/{requirement_id}",
    response_model=TenderRequirementRead,
)
def edit_tender_requirement(
    company_id: UUID,
    tender_id: UUID,
    requirement_id: UUID,
    data: TenderRequirementEdit,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderRequirementRead:
    service = TenderService(session, company_id)
    service.get_tender(tender_id)
    requirement = service.edit_requirement(tender_id, requirement_id, data)
    session.commit()
    session.refresh(requirement)
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, requirement.document_id)
    if document is None:
        raise ApplicationError(
            404,
            "tender_document_not_found",
            "Not found",
            "Tender source document not found.",
        )
    return _requirement_response(requirement, document.original_filename)


@router.post(
    "/{tender_id}/requirements/{requirement_id}/review",
    response_model=TenderRequirementRead,
)
def review_tender_requirement(
    company_id: UUID,
    tender_id: UUID,
    requirement_id: UUID,
    data: TenderRequirementReview,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> TenderRequirementRead:
    service = TenderService(session, company_id)
    service.get_tender(tender_id)
    requirement = service.review_requirement(tender_id, requirement_id, data)
    session.commit()
    session.refresh(requirement)
    background_tasks.add_task(
        resume_workflows_for_review,
        request.app.state.session_factory,
        request.app.state.workflow_runner,
        company_id,
        tender_id=tender_id,
        document_id=requirement.document_id,
        decision=data.decision,
    )
    repository = TenderRepository(session, company_id)
    document = repository.get_document(tender_id, requirement.document_id)
    if document is None:
        raise ApplicationError(
            404,
            "tender_document_not_found",
            "Not found",
            "Tender source document not found.",
        )
    return _requirement_response(requirement, document.original_filename)


def _requirement_response(
    requirement: TenderRequirement,
    source_document: str,
) -> TenderRequirementRead:
    return TenderRequirementRead(
        id=requirement.id,
        tender_id=requirement.tender_id,
        document_id=requirement.document_id,
        analysis_run_id=requirement.analysis_run_id,
        category=requirement.category,
        original_wording=requirement.original_wording,
        reviewed_wording=requirement.reviewed_wording,
        review_status=requirement.review_status,
        reviewed_at=requirement.reviewed_at,
        source_document=source_document,
        source_page=requirement.source_page,
        extraction_method=requirement.extraction_method,
        created_at=requirement.created_at,
    )


def _document_response(
    session: Session,
    repository: TenderRepository,
    document: TenderDocument,
) -> TenderDocumentRead:
    job = session.get(Job, document.current_job_id) if document.current_job_id else None
    analysis = repository.latest_analysis(document.id)
    response = TenderDocumentRead.model_validate(document)
    return response.model_copy(
        update={
            "job_status": job.status if job else None,
            "progress": build_document_progress(
                document.extraction_status, job, document.page_count
            ),
            "latest_analysis": (
                TenderAnalysisRunRead.model_validate(analysis) if analysis else None
            ),
        }
    )


def _corrigendum_change_response(
    repository: TenderRepository,
    change: TenderRequirementChange,
    document: TenderDocument | None,
    *,
    source_document: str | None = None,
    original_source_document: str | None = None,
    sequence_number: int | None = None,
) -> TenderRequirementChangeRead:
    if document is None:
        raise ApplicationError(
            404,
            "corrigendum_not_found",
            "Not found",
            "Corrigendum document not found.",
        )
    if source_document is None:
        source_document = document.original_filename
    if original_source_document is None and change.original_source_document_id is not None:
        original = repository.get_document(
            change.tender_id,
            change.original_source_document_id,
        )
        original_source_document = original.original_filename if original else None
    return TenderRequirementChangeRead(
        id=change.id,
        tender_id=change.tender_id,
        corrigendum_document_id=change.corrigendum_document_id,
        analysis_run_id=change.analysis_run_id,
        category=change.category,
        change_type=change.change_type,
        lineage_id=change.lineage_id,
        baseline_requirement_id=change.baseline_requirement_id,
        baseline_change_id=change.baseline_change_id,
        correction_of_change_id=change.correction_of_change_id,
        original_wording=change.original_wording,
        original_source_document=original_source_document,
        original_source_page=change.original_source_page,
        amended_wording=change.amended_wording,
        reviewed_wording=change.reviewed_wording,
        source_wording=change.source_wording,
        source_document=source_document,
        source_page=change.source_page,
        source_support_status=(
            "verified"
            if change.change_type == "removed"
            or source_text_supports_requirement(
                change.reviewed_wording or change.amended_wording or "",
                change.source_wording,
            )
            else "insufficient"
        ),
        corrigendum_sequence=(
            sequence_number if sequence_number is not None else document.sequence_number
        ),
        review_status=change.review_status,
        reviewed_at=change.reviewed_at,
        created_at=change.created_at,
    )
