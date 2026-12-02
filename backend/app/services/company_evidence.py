import inspect
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agents.company_evidence import (
    CompanyEvidenceCandidate,
    CompanyEvidenceInterpreter,
)
from app.agents.tender_llm import InvalidTenderInterpretation
from app.core.errors import ApplicationError
from app.documents.pdf import TenderProcessingError, extract_document_pages
from app.models.company_evidence import CompanyDocument, CompanyEvidence, CompanyEvidenceRun
from app.models.job import Job
from app.repositories.company_evidence import CompanyEvidenceRepository
from app.schemas.company_evidence import CompanyEvidenceEdit, CompanyEvidenceReview
from app.services.jobs import JobService
from app.services.progress import is_job_cancelled, update_job_progress
from app.storage.company_documents import CompanyDocumentStorage

COMPANY_EVIDENCE_JOB_TYPE = "company.extract_evidence"
logger = logging.getLogger("clausewise.company_evidence_worker")


class CompanyEvidenceProcessingService:
    def __init__(
        self,
        session: Session,
        company_id: UUID,
        storage: CompanyDocumentStorage,
        *,
        agent: CompanyEvidenceInterpreter | None,
        max_pages: int = 500,
    ) -> None:
        self.session = session
        self.company_id = company_id
        self.storage = storage
        self.agent = agent
        self.max_pages = max_pages
        self.repository = CompanyEvidenceRepository(session, company_id)

    def process(self, document_id: UUID, job_id: UUID) -> dict[str, object]:
        document = self.repository.get_document(document_id)
        if document is None or document.current_job_id != job_id:
            raise TenderProcessingError(
                "company_document_not_found",
                "The company document for this processing job no longer exists.",
            )
        job = self.session.scalar(
            select(Job).where(
                Job.id == job_id,
                Job.company_id == self.company_id,
                Job.job_type == COMPANY_EVIDENCE_JOB_TYPE,
                Job.status == "processing",
            )
        )
        if job is None:
            raise TenderProcessingError(
                "company_evidence_job_not_found",
                "The company evidence job is not available for processing.",
            )

        run = self.session.scalar(
            select(CompanyEvidenceRun).where(
                CompanyEvidenceRun.company_id == self.company_id,
                CompanyEvidenceRun.job_id == job_id,
            )
        )
        if run is None:
            run = CompanyEvidenceRun(
                company_id=self.company_id,
                document_id=document_id,
                job_id=job_id,
                status="processing",
            )
            self.session.add(run)
            self.session.flush()
        else:
            run.status = "processing"
            run.error_code = None
            run.error_message = None
        document.extraction_status = "processing"
        document.extraction_error = None
        self.session.commit()
        update_job_progress(
            self.session,
            job_id,
            percent=15,
            current_step="extract_text",
            step_label="Extracting selectable text from PDF...",
        )

        def _on_ocr_page(page_number: int, total_ocr_pages: int) -> None:
            update_job_progress(
                self.session,
                job_id,
                percent=15 + int(18 * page_number / max(1, total_ocr_pages)),
                current_step="extract_text",
                step_label=f"Fast local OCR · scanned page {page_number}/{total_ocr_pages}...",
            )

        page_texts = extract_document_pages(
            self.storage.path_for(document.storage_key),
            max_pages=self.max_pages,
            original_filename=document.original_filename,
            content_type=document.content_type,
            on_ocr_page=_on_ocr_page,
            should_cancel=lambda: is_job_cancelled(self.session, job_id),
        )
        run.page_count = len(page_texts)
        document.page_count = len(page_texts)
        if not any(text.strip() for text in page_texts):
            run.status = "needs_ocr"
            run.error_code = "needs_ocr"
            run.error_message = (
                "No readable text could be extracted, even after local OCR. Upload a clearer PDF."
            )
            run.completed_at = datetime.now(UTC)
            document.extraction_status = "needs_ocr"
            document.extraction_error = run.error_message
            result = {"extraction_status": "needs_ocr", "page_count": len(page_texts)}
            JobService(self.session, self.company_id).complete(job_id, result)
            self.session.commit()
            return result
        if self.agent is None:
            raise TenderProcessingError(
                "company_evidence_llm_not_configured",
                "Company evidence extraction requires the configured Ollama provider. "
                "No rule-based fallback is used.",
            )

        update_job_progress(
            self.session,
            job_id,
            percent=35,
            current_step="ai_analysis",
            step_label=f"Analyzing {len(page_texts)} pages with AI for company evidence...",
        )
        if is_job_cancelled(self.session, job_id):
            raise TenderProcessingError("cancelled_by_user", "Processing cancelled by user.")

        def _on_chunk(chunk_idx: int, total_chunks: int, start_page: int, end_page: int) -> None:
            pct = 35 + int(50 * (chunk_idx - 1) / max(1, total_chunks))
            update_job_progress(
                self.session,
                job_id,
                percent=pct,
                current_step="ai_analysis",
                step_label=f"AI analysis (batch {chunk_idx}/{total_chunks} · pages {start_page}–{end_page})",
            )

        try:
            sig = inspect.signature(self.agent.analyze)
            if "on_chunk" in sig.parameters:
                candidates = self.agent.analyze(
                    page_texts,
                    source_document_id=document_id,
                    on_chunk=_on_chunk,
                    should_cancel=lambda: is_job_cancelled(self.session, job_id),
                )
            else:
                candidates = self.agent.analyze(page_texts, source_document_id=document_id)
        except InvalidTenderInterpretation as exc:
            raise TenderProcessingError("invalid_llm_output", str(exc)) from exc
        if is_job_cancelled(self.session, job_id):
            raise TenderProcessingError("cancelled_by_user", "Processing cancelled by user.")
        if any(candidate.source_document_id != document_id for candidate in candidates):
            raise TenderProcessingError(
                "invalid_evidence_source",
                "The evidence model returned a candidate linked to a different source document.",
            )

        update_job_progress(
            self.session,
            job_id,
            percent=85,
            current_step="save_results",
            step_label=f"Verifying and saving {len(candidates)} evidence candidates...",
        )

        for candidate in candidates:
            existing = self.session.scalar(
                select(CompanyEvidence).where(
                    CompanyEvidence.company_id == self.company_id,
                    CompanyEvidence.document_id == document_id,
                    CompanyEvidence.content_hash == candidate.content_hash,
                )
            )
            if existing is None:
                self.session.add(
                    _evidence_record(
                        candidate,
                        company_id=self.company_id,
                        document_id=document_id,
                        run_id=run.id,
                    )
                )

        run.status = "completed"
        run.evidence_count = len(candidates)
        run.error_code = None
        run.error_message = None
        run.completed_at = datetime.now(UTC)
        document.extraction_status = "completed"
        document.extraction_error = None
        result = {
            "extraction_status": "completed",
            "page_count": len(page_texts),
            "evidence_count": len(candidates),
        }
        JobService(self.session, self.company_id).complete(job_id, result)
        self.session.commit()
        return result


class CompanyEvidenceReviewService:
    def __init__(self, session: Session, company_id: UUID) -> None:
        self.session = session
        self.company_id = company_id
        self.repository = CompanyEvidenceRepository(session, company_id)

    def edit(
        self,
        evidence_id: UUID,
        data: CompanyEvidenceEdit,
    ) -> CompanyEvidence:
        evidence = self._get_pending(evidence_id)
        evidence.reviewed_value = data.reviewed_value
        self.session.flush()
        return evidence

    def review(
        self,
        evidence_id: UUID,
        data: CompanyEvidenceReview,
    ) -> CompanyEvidence:
        evidence = self._get_pending(evidence_id)
        if data.decision == "approved":
            effective_value = evidence.reviewed_value or evidence.extracted_value
            if _normalize_source_text(effective_value) not in _normalize_source_text(
                evidence.source_wording
            ):
                raise ApplicationError(
                    422,
                    "evidence_value_source_unsupported",
                    "Source support required",
                    "The approved evidence value must be an exact excerpt from its "
                    "validated source wording.",
                )
        evidence.review_status = data.decision
        evidence.reviewed_at = datetime.now(UTC)
        self.session.flush()
        return evidence

    def _get_pending(self, evidence_id: UUID) -> CompanyEvidence:
        evidence = self.repository.get_evidence(evidence_id)
        if evidence is None:
            raise ApplicationError(
                404,
                "company_evidence_not_found",
                "Not found",
                "Company evidence was not found.",
            )
        if evidence.review_status != "pending":
            raise ApplicationError(
                409,
                "company_evidence_already_reviewed",
                "Conflict",
                "Only pending evidence can be edited or reviewed.",
            )
        return evidence


def run_company_evidence_job(
    session_factory: sessionmaker[Session],
    company_id: UUID,
    document_id: UUID,
    job_id: UUID,
    storage: CompanyDocumentStorage,
    *,
    agent: CompanyEvidenceInterpreter | None,
    max_pages: int,
) -> None:
    while True:
        with session_factory() as session:
            job = JobService(session, company_id).claim(
                job_id,
                job_type=COMPANY_EVIDENCE_JOB_TYPE,
            )
            if job is None:
                return
            repository = CompanyEvidenceRepository(session, company_id)
            document = repository.get_document(document_id)
            if document is None or document.current_job_id != job_id:
                JobService(session, company_id).fail(
                    job_id,
                    "company_document_not_found",
                    retryable=False,
                )
                session.commit()
                return
            document.extraction_status = "processing"
            document.extraction_error = None
            session.commit()

        try:
            with session_factory() as session:
                CompanyEvidenceProcessingService(
                    session,
                    company_id,
                    storage,
                    agent=agent,
                    max_pages=max_pages,
                ).process(document_id, job_id)
            return
        except TenderProcessingError as exc:
            _record_failure(
                session_factory,
                company_id,
                document_id,
                job_id,
                exc.code,
                exc.detail,
                retryable=False,
            )
            return
        except Exception:
            logger.exception(
                "company_evidence_job_failed",
                extra={
                    "company_id": str(company_id),
                    "document_id": str(document_id),
                    "job_id": str(job_id),
                },
            )
            _record_failure(
                session_factory,
                company_id,
                document_id,
                job_id,
                "company_evidence_processing_failed",
                "Evidence extraction failed. Check the local Ollama service and retry.",
                retryable=True,
            )
            with session_factory() as session:
                job = JobService(session, company_id).get_job(job_id)
                if job.status != "pending":
                    return


def _record_failure(
    session_factory: sessionmaker[Session],
    company_id: UUID,
    document_id: UUID,
    job_id: UUID,
    error_code: str,
    error_message: str,
    *,
    retryable: bool,
) -> None:
    with session_factory() as session:
        repository = CompanyEvidenceRepository(session, company_id)
        document = repository.get_document(document_id)
        if document is None or document.current_job_id != job_id:
            return
        job_service = JobService(session, company_id)
        job_service.fail(job_id, error_code, retryable=retryable)
        job = job_service.get_job(job_id)
        document.extraction_status = "pending" if job.status == "pending" else "failed"
        document.extraction_error = error_message
        run = session.scalar(
            select(CompanyEvidenceRun).where(
                CompanyEvidenceRun.company_id == company_id,
                CompanyEvidenceRun.job_id == job_id,
            )
        )
        if run is not None:
            run.status = "failed"
            run.error_code = error_code
            run.error_message = error_message
            run.completed_at = datetime.now(UTC)
        session.commit()


def _evidence_record(
    candidate: CompanyEvidenceCandidate,
    *,
    company_id: UUID,
    document_id: UUID,
    run_id: UUID,
) -> CompanyEvidence:
    return CompanyEvidence(
        company_id=company_id,
        document_id=document_id,
        run_id=run_id,
        category=candidate.category,
        extracted_value=candidate.extracted_value,
        financial_year=candidate.financial_year,
        validity_period=candidate.validity_period,
        source_wording=candidate.source_wording,
        source_page=candidate.source_page,
        extraction_status=candidate.extraction_status,
        content_hash=candidate.content_hash,
        review_status="pending",
    )


def _normalize_source_text(value: str) -> str:
    return " ".join(value.split())
