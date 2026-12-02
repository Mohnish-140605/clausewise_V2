import inspect
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agents.tender_analysis import (
    AnalysisFinding,
    TenderAnalysisAgent,
    TenderRequirementInterpreter,
)
from app.agents.tender_llm import InvalidTenderInterpretation
from app.documents.pdf import TenderProcessingError, extract_document_pages
from app.models.job import Job
from app.models.tender import TenderAnalysisRun, TenderDocument, TenderRequirement
from app.repositories.tenders import TenderRepository
from app.services.jobs import JobService
from app.services.progress import is_job_cancelled, update_job_progress
from app.storage.tender_documents import TenderDocumentStorage

TENDER_ANALYSIS_JOB_TYPE = "tender.analyze_original"
logger = logging.getLogger("clausewise.tender_worker")


class TenderAnalysisService:
    def __init__(
        self,
        session: Session,
        company_id: UUID,
        storage: TenderDocumentStorage,
        *,
        agent: TenderRequirementInterpreter | None = None,
        max_pages: int = 500,
    ) -> None:
        self.session = session
        self.company_id = company_id
        self.storage = storage
        self.agent = agent or TenderAnalysisAgent()
        self.max_pages = max_pages
        self.repository = TenderRepository(session, company_id)

    def process(self, tender_id: UUID, document_id: UUID, job_id: UUID) -> dict[str, object]:
        document = self.repository.get_document(tender_id, document_id)
        if document is None or document.current_job_id != job_id:
            raise TenderProcessingError(
                "tender_document_not_found",
                "The tender document for this processing job no longer exists.",
            )
        job = self.session.scalar(
            select(Job).where(
                Job.id == job_id,
                Job.company_id == self.company_id,
                Job.job_type == TENDER_ANALYSIS_JOB_TYPE,
                Job.status == "processing",
            )
        )
        if job is None:
            raise TenderProcessingError(
                "analysis_job_not_found",
                "The tender analysis job is not available for processing.",
            )

        run = self.session.scalar(
            select(TenderAnalysisRun).where(
                TenderAnalysisRun.company_id == self.company_id,
                TenderAnalysisRun.job_id == job_id,
            )
        )
        if run is None:
            run = TenderAnalysisRun(
                company_id=self.company_id,
                tender_id=tender_id,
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
            step_label="Extracting selectable text from tender PDF...",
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
            _, findings = TenderAnalysisAgent().analyze(
                page_texts,
                source_document_id=document_id,
            )
            findings.append(
                AnalysisFinding(
                    category="document",
                    status="needs_ocr",
                    message=(
                        "No readable text could be extracted, even after local OCR; upload a clearer PDF "
                        "or review the source manually."
                    ),
                )
            )
            run.status = "needs_ocr"
            run.findings = [finding.__dict__ for finding in findings]
            run.review_required = True
            run.completed_at = datetime.now(UTC)
            document.extraction_status = "needs_ocr"
            document.extraction_error = (
                "No readable text could be extracted, even after local OCR."
            )
            result = {"extraction_status": "needs_ocr", "page_count": len(page_texts)}
            JobService(self.session, self.company_id).complete(job_id, result)
            self.session.commit()
            return result

        update_job_progress(
            self.session,
            job_id,
            percent=35,
            current_step="ai_analysis",
            step_label=f"Analyzing {len(page_texts)} pages with AI for tender clauses...",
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
                candidates, findings = self.agent.analyze(
                    page_texts,
                    source_document_id=document_id,
                    on_chunk=_on_chunk,
                    should_cancel=lambda: is_job_cancelled(self.session, job_id),
                )
            else:
                candidates, findings = self.agent.analyze(
                    page_texts,
                    source_document_id=document_id,
                )
        except InvalidTenderInterpretation as exc:
            raise TenderProcessingError("invalid_llm_output", str(exc)) from exc
        if is_job_cancelled(self.session, job_id):
            raise TenderProcessingError("cancelled_by_user", "Processing cancelled by user.")
        if any(candidate.source_document_id != document_id for candidate in candidates):
            raise TenderProcessingError(
                "invalid_analysis_source",
                "The analysis returned a candidate linked to a different source document.",
            )
        update_job_progress(
            self.session,
            job_id,
            percent=85,
            current_step="save_results",
            step_label=f"Verifying and saving {len(candidates)} extracted requirements...",
        )
        if not candidates:
            suspected_candidates, _ = TenderAnalysisAgent().analyze(
                page_texts,
                source_document_id=document_id,
            )
            if suspected_candidates:
                categories = ", ".join(
                    sorted({candidate.category for candidate in suspected_candidates})
                )
                pages = ", ".join(
                    str(page)
                    for page in sorted(
                        {candidate.source_page for candidate in suspected_candidates}
                    )
                )
                message = (
                    "The analysis returned no requirement candidates, but the rule-based "
                    f"check flagged possible signals in {categories} on page(s) {pages}. "
                    "This check is only a warning; no rule-based passages were stored as "
                    "requirements. Review the original PDF before confirming that no "
                    "requirements were missed."
                )
            else:
                message = (
                    "The analysis returned no requirement candidates and the rule-based "
                    "check found no likely signals. This check is not exhaustive. Review "
                    "the entire original PDF before confirming that no requirements were "
                    "missed."
                )
            findings.append(
                AnalysisFinding(
                    category="empty_result",
                    status="review_required",
                    message=message,
                )
            )
        run.status = "completed"
        run.findings = [finding.__dict__ for finding in findings]
        run.review_required = True
        run.completed_at = datetime.now(UTC)
        document.extraction_status = "completed"
        document.extraction_error = None
        for candidate in candidates:
            existing = self.session.scalar(
                select(TenderRequirement).where(
                    TenderRequirement.document_id == document_id,
                    TenderRequirement.category == candidate.category,
                    TenderRequirement.source_page == candidate.source_page,
                    TenderRequirement.content_hash == candidate.content_hash,
                )
            )
            if existing is None:
                self.session.add(
                    TenderRequirement(
                        company_id=self.company_id,
                        tender_id=tender_id,
                        document_id=document_id,
                        analysis_run_id=run.id,
                        category=candidate.category,
                        original_wording=candidate.original_wording,
                        source_page=candidate.source_page,
                        content_hash=candidate.content_hash,
                        extraction_method=candidate.extraction_method,
                    )
                )
            else:
                existing.analysis_run_id = run.id
                existing.original_wording = candidate.original_wording
                existing.extraction_method = candidate.extraction_method

        result = {
            "extraction_status": "completed",
            "page_count": len(page_texts),
            "requirement_count": len(candidates),
            "not_found_categories": [
                finding["category"]
                for finding in run.findings
                if finding["status"] == "not_found"
            ],
        }
        JobService(self.session, self.company_id).complete(job_id, result)
        self.session.commit()
        return result


def run_tender_analysis_job(
    session_factory: sessionmaker[Session],
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    job_id: UUID,
    storage: TenderDocumentStorage,
    *,
    max_pages: int,
    agent: TenderRequirementInterpreter | None = None,
) -> None:
    while True:
        with session_factory() as session:
            job = JobService(session, company_id).claim(
                job_id,
                job_type=TENDER_ANALYSIS_JOB_TYPE,
            )
            if job is None:
                return
            repository = TenderRepository(session, company_id)
            document = repository.get_document(tender_id, document_id)
            if document is None or document.current_job_id != job_id:
                JobService(session, company_id).fail(
                    job_id,
                    "tender_document_not_found",
                    retryable=False,
                )
                session.commit()
                return
            document.extraction_status = "processing"
            document.extraction_error = None
            session.commit()

        try:
            with session_factory() as session:
                TenderAnalysisService(
                    session,
                    company_id,
                    storage,
                    agent=agent,
                    max_pages=max_pages,
                ).process(tender_id, document_id, job_id)
            return
        except TenderProcessingError as exc:
            _record_job_failure(
                session_factory,
                company_id,
                tender_id,
                document_id,
                job_id,
                exc.code,
                exc.detail,
                retryable=False,
            )
            return
        except Exception:
            logger.exception(
                "tender_analysis_job_failed",
                extra={"company_id": str(company_id), "job_id": str(job_id)},
            )
            _record_job_failure(
                session_factory,
                company_id,
                tender_id,
                document_id,
                job_id,
                "analysis_processing_failed",
                "Tender processing failed after an unexpected error. Check server logs.",
                retryable=True,
            )
            with session_factory() as session:
                job = JobService(session, company_id).get_job(job_id)
                if job.status != "pending":
                    return


def _record_job_failure(
    session_factory: sessionmaker[Session],
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    job_id: UUID,
    error_code: str,
    error_message: str,
    *,
    retryable: bool,
) -> None:
    with session_factory() as session:
        document = TenderRepository(session, company_id).get_document(tender_id, document_id)
        if document is None or document.current_job_id != job_id:
            return
        job_service = JobService(session, company_id)
        job_service.fail(job_id, error_code, retryable=retryable)
        job = job_service.get_job(job_id)
        document.extraction_status = "pending" if job.status == "pending" else "failed"
        document.extraction_error = error_message
        run = session.scalar(
            select(TenderAnalysisRun).where(
                TenderAnalysisRun.company_id == company_id,
                TenderAnalysisRun.job_id == job_id,
            )
        )
        if run is not None:
            run.status = "failed"
            run.error_code = error_code
            run.error_message = error_message
            run.completed_at = datetime.now(UTC)
        session.commit()
