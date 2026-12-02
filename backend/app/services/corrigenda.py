import logging
import re
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agents.corrigendum_analysis import (
    CorrigendumAnalysisAgent,
    RequirementChangeCandidate,
    source_text_supports_requirement,
)
from app.agents.tender_llm import InvalidTenderInterpretation
from app.core.errors import ApplicationError
from app.documents.pdf import TenderProcessingError, extract_document_pages
from app.models.job import Job
from app.models.tender import (
    TenderAnalysisRun,
    TenderRequirementChange,
)
from app.repositories.tenders import TenderRepository
from app.schemas.tender import (
    TenderRequirementChangeEdit,
    TenderRequirementChangeReview,
    TenderRequirementCorrectionCreate,
)
from app.services.jobs import JobService
from app.services.progress import is_job_cancelled, update_job_progress
from app.services.requirement_versions import (
    EffectiveRequirement,
    RequirementVersionError,
    build_latest_approved_requirements,
    ensure_change_applies_to_latest,
)
from app.storage.tender_documents import TenderDocumentStorage

CORRIGENDUM_ANALYSIS_JOB_TYPE = "tender.analyze_corrigendum"
logger = logging.getLogger("clausewise.corrigendum_worker")


class CorrigendumAnalysisService:
    def __init__(
        self,
        session: Session,
        company_id: UUID,
        storage: TenderDocumentStorage,
        *,
        agent: CorrigendumAnalysisAgent | None,
        max_pages: int = 500,
    ) -> None:
        self.session = session
        self.company_id = company_id
        self.storage = storage
        self.agent = agent
        self.max_pages = max_pages
        self.repository = TenderRepository(session, company_id)

    def process(
        self,
        tender_id: UUID,
        document_id: UUID,
        job_id: UUID,
    ) -> dict[str, object]:
        document = self.repository.get_document(tender_id, document_id)
        if (
            document is None
            or document.document_kind != "corrigendum"
            or document.current_job_id != job_id
        ):
            raise TenderProcessingError(
                "corrigendum_not_found",
                "The corrigendum document for this processing job no longer exists.",
            )
        job = self.session.scalar(
            select(Job).where(
                Job.id == job_id,
                Job.company_id == self.company_id,
                Job.job_type == CORRIGENDUM_ANALYSIS_JOB_TYPE,
                Job.status == "processing",
            )
        )
        if job is None:
            raise TenderProcessingError(
                "corrigendum_job_not_found",
                "The corrigendum analysis job is not available for processing.",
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
            step_label="Extracting selectable text from corrigendum PDF...",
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
            run.findings = [
                {
                    "category": "document",
                    "status": "needs_ocr",
                    "message": (
                        "No readable text could be extracted, even after local OCR; upload a clearer "
                        "corrigendum PDF before evaluating later amendments."
                    ),
                }
            ]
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

        prior_document = self.repository.unresolved_prior_corrigendum(
            tender_id,
            document.sequence_number,
        )
        if prior_document is not None:
            raise TenderProcessingError(
                "previous_corrigendum_unresolved",
                "Review or successfully process earlier corrigenda before analyzing this one.",
            )
        if self.agent is None:
            raise TenderProcessingError(
                "corrigendum_llm_not_configured",
                "Corrigendum analysis requires the configured Ollama provider; "
                "no rule-based fallback is used.",
            )

        try:
            baseline = build_latest_approved_requirements(self.repository, tender_id)
            supported_baseline = [item for item in baseline if item.source_supported]
            if not supported_baseline:
                raise TenderProcessingError(
                    "no_source_verified_baseline",
                    "At least one approved requirement with fully supported source wording "
                    "is required before analyzing corrigendum changes.",
                )
            update_job_progress(
                self.session,
                job_id,
                percent=35,
                current_step="ai_analysis",
                step_label=f"Analyzing {len(page_texts)} corrigendum pages against {len(supported_baseline)} baseline clauses...",
            )
            candidates = self.agent.analyze(
                page_texts,
                source_document_id=document_id,
                baseline_requirements=[item.approved for item in supported_baseline],
            )
        except InvalidTenderInterpretation as exc:
            raise TenderProcessingError("invalid_llm_output", str(exc)) from exc
        except RequirementVersionError as exc:
            raise TenderProcessingError("invalid_requirement_history", str(exc)) from exc

        update_job_progress(
            self.session,
            job_id,
            percent=85,
            current_step="save_results",
            step_label=f"Validating and saving {len(candidates)} corrigendum changes...",
        )

        run.status = "completed"
        run.findings = [
            {
                "category": "analysis",
                "status": "review_required",
                "message": (
                    "AI-detected corrigendum changes are unverified candidates. "
                    "Approve changes individually before they affect latest requirements."
                ),
            }
        ]
        if not candidates:
            run.findings.append(
                {
                    "category": "changes",
                    "status": "not_found",
                    "message": (
                        "No supported changes were identified. Review the corrigendum manually; "
                        "unchanged requirements were not treated as amendments."
                    ),
                }
            )
        run.review_required = True
        run.completed_at = datetime.now(UTC)
        document.extraction_status = "completed"
        document.extraction_error = None

        for candidate in candidates:
            existing = self.session.scalar(
                select(TenderRequirementChange).where(
                    TenderRequirementChange.company_id == self.company_id,
                    TenderRequirementChange.corrigendum_document_id == document_id,
                    TenderRequirementChange.change_key == candidate.change_key,
                )
            )
            if existing is None:
                self.session.add(
                    _change_record(
                        candidate,
                        company_id=self.company_id,
                        tender_id=tender_id,
                        corrigendum_document_id=document_id,
                        analysis_run_id=run.id,
                    )
                )
            else:
                existing.analysis_run_id = run.id

        result = {
            "extraction_status": "completed",
            "page_count": len(page_texts),
            "change_count": len(candidates),
        }
        JobService(self.session, self.company_id).complete(job_id, result)
        self.session.commit()
        return result


class CorrigendumReviewService:
    def __init__(self, session: Session, company_id: UUID) -> None:
        self.session = session
        self.company_id = company_id
        self.repository = TenderRepository(session, company_id)

    def create_correction(
        self,
        tender_id: UUID,
        document_id: UUID,
        change_id: UUID,
        data: TenderRequirementCorrectionCreate,
        page_texts: list[str],
    ) -> TenderRequirementChange:
        parent = self.repository.get_latest_corrigendum_change(
            tender_id,
            document_id,
            change_id,
        )
        if parent is None:
            raise ApplicationError(
                404,
                "corrigendum_change_not_found",
                "Not found",
                "Corrigendum change not found.",
            )
        if parent.review_status != "approved":
            raise ApplicationError(
                409,
                "correction_requires_approved_change",
                "Conflict",
                "Only an already-approved change can be corrected or superseded.",
            )
        parent_wording = parent.reviewed_wording or parent.amended_wording or ""
        if parent.change_type == "removed" or source_text_supports_requirement(
            parent_wording,
            parent.source_wording,
        ):
            raise ApplicationError(
                409,
                "correction_not_required",
                "Conflict",
                "This approved change does not have unsupported amended wording.",
            )
        if not page_texts:
            raise ApplicationError(
                422,
                "corrigendum_source_unavailable",
                "Source unavailable",
                "The corrigendum PDF has no readable pages to validate.",
            )
        if data.source_page > len(page_texts):
            raise ApplicationError(
                422,
                "correction_source_page_invalid",
                "Invalid source page",
                "The cited source page is not present in the corrigendum PDF.",
            )

        wording = _normalize_source_text(data.wording)
        source_wording = _normalize_source_text(data.source_wording)
        source_page = _normalize_source_text(page_texts[data.source_page - 1])
        if wording != source_wording or source_wording not in source_page:
            raise ApplicationError(
                422,
                "correction_source_mismatch",
                "Exact source wording required",
                "The requirement wording must exactly match its cited source passage on "
                "the selected corrigendum page.",
            )
        if re.search(r"[.!?]\s+[A-Z]", wording):
            raise ApplicationError(
                422,
                "correction_contains_multiple_requirements",
                "Separate requirements required",
                "Submit each independently assessable statement as a separate correction "
                "with its own exact source wording and page.",
            )

        latest = build_latest_approved_requirements(self.repository, tender_id)
        baseline: EffectiveRequirement | None = None
        if data.change_type == "modified":
            baseline = next(
                (
                    item
                    for item in latest
                    if item.approved.lineage_id == parent.lineage_id
                ),
                None,
            )
            if baseline is None or baseline.approved.category != data.category:
                raise ApplicationError(
                    409,
                    "correction_baseline_unavailable",
                    "Current requirement unavailable",
                    "A modified correction must use the current source-supported requirement "
                    "in the same category. Use an added correction for an independent clause.",
                )
        baseline_approved = baseline.approved if baseline is not None else None
        digest = sha256(
            "|".join(
                (
                    str(parent.id),
                    data.change_type,
                    data.category,
                    wording,
                    source_wording,
                    str(data.source_page),
                )
            ).encode("utf-8")
        ).hexdigest()
        duplicate = self.session.scalar(
            select(TenderRequirementChange).where(
                TenderRequirementChange.company_id == self.company_id,
                TenderRequirementChange.corrigendum_document_id == document_id,
                TenderRequirementChange.change_key == digest,
            )
        )
        if duplicate is not None and duplicate.review_status != "rejected":
            raise ApplicationError(
                409,
                "duplicate_correction_candidate",
                "Conflict",
                "An identical correction candidate already exists for this approved change.",
            )
        if duplicate is not None:
            digest = sha256(f"{digest}|retry:{uuid4()}".encode("utf-8")).hexdigest()
        candidate = RequirementChangeCandidate(
            category=data.category,
            change_type=data.change_type,
            lineage_id=baseline_approved.lineage_id if baseline_approved else uuid4(),
            baseline_requirement_id=(
                baseline_approved.version_id
                if baseline_approved and baseline_approved.version_kind == "requirement"
                else None
            ),
            baseline_change_id=(
                baseline_approved.version_id
                if baseline_approved and baseline_approved.version_kind == "change"
                else None
            ),
            original_wording=baseline_approved.wording if baseline_approved else None,
            original_source_document_id=(
                baseline_approved.source_document_id if baseline_approved else None
            ),
            original_source_page=baseline_approved.source_page if baseline_approved else None,
            amended_wording=wording,
            source_wording=source_wording,
            source_page=data.source_page,
            change_key=digest,
            correction_of_change_id=parent.id,
        )
        change = _change_record(
            candidate,
            company_id=self.company_id,
            tender_id=tender_id,
            corrigendum_document_id=document_id,
            analysis_run_id=parent.analysis_run_id,
        )
        self.session.add(change)
        self.session.flush()
        return change

    def edit_change(
        self,
        tender_id: UUID,
        document_id: UUID,
        change_id: UUID,
        data: TenderRequirementChangeEdit,
    ) -> TenderRequirementChange:
        change = self._get_pending_change(tender_id, document_id, change_id)
        change.reviewed_wording = data.reviewed_wording
        self.session.flush()
        return change

    def review_change(
        self,
        tender_id: UUID,
        document_id: UUID,
        change_id: UUID,
        data: TenderRequirementChangeReview,
    ) -> TenderRequirementChange:
        change = self._get_pending_change(tender_id, document_id, change_id)
        if data.decision == "approved":
            document = self.repository.get_document(tender_id, document_id)
            if document is None:
                raise ApplicationError(
                    404,
                    "corrigendum_not_found",
                    "Not found",
                    "Corrigendum document not found.",
                )
            previous = self.repository.unresolved_prior_corrigendum(
                tender_id,
                document.sequence_number,
            )
            if previous is not None:
                raise ApplicationError(
                    409,
                    "previous_corrigendum_unresolved",
                    "Conflict",
                    "Review or successfully process earlier corrigenda first.",
                )
            if change.correction_of_change_id is not None:
                parent = self.repository.get_latest_corrigendum_change(
                    tender_id,
                    document_id,
                    change.correction_of_change_id,
                )
                parent_wording = (
                    (parent.reviewed_wording or parent.amended_wording or "")
                    if parent is not None
                    else ""
                )
                if (
                    parent is None
                    or parent.review_status != "approved"
                    or parent.change_type == "removed"
                    or source_text_supports_requirement(
                        parent_wording,
                        parent.source_wording,
                    )
                ):
                    raise ApplicationError(
                        409,
                        "correction_parent_invalid",
                        "Conflict",
                        "The correction must supersede an approved change that remains "
                        "unsupported by its cited source.",
                    )
            try:
                latest = build_latest_approved_requirements(self.repository, tender_id)
                ensure_change_applies_to_latest(change, latest)
            except RequirementVersionError as exc:
                raise ApplicationError(
                    409,
                    "stale_corrigendum_change",
                    "Conflict",
                    str(exc),
                ) from exc
            if change.change_type in ("added", "modified") and not (
                change.reviewed_wording or change.amended_wording
            ):
                raise ApplicationError(
                    409,
                    "amended_wording_required",
                    "Conflict",
                    "An approved addition or modification must have requirement wording.",
                )
            if change.change_type in ("added", "modified") and not (
                source_text_supports_requirement(
                    change.reviewed_wording or change.amended_wording or "",
                    change.source_wording,
                )
            ):
                raise ApplicationError(
                    409,
                    "amended_wording_source_unsupported",
                    "Source support required",
                    "The amended wording includes statements not supported by its cited "
                    "corrigendum evidence. Edit it to match the cited source text before approval.",
                )
            if change.correction_of_change_id is not None and (
                _normalize_source_text(change.reviewed_wording or change.amended_wording or "")
                != _normalize_source_text(change.source_wording)
                or re.search(
                    r"[.!?]\s+[A-Z]",
                    _normalize_source_text(
                    change.reviewed_wording or change.amended_wording or ""
                    ),
                )
            ):
                raise ApplicationError(
                    409,
                    "correction_wording_not_exact",
                    "Exact wording required",
                    "A correction must retain one independently assessable clause that "
                    "exactly matches its cited source wording.",
                )

        change.review_status = data.decision
        change.reviewed_at = datetime.now(UTC)
        self.session.flush()
        return change

    def confirm_no_changes(
        self,
        tender_id: UUID,
        document_id: UUID,
    ) -> TenderAnalysisRun:
        document = self.repository.get_document(tender_id, document_id)
        if document is None or document.document_kind != "corrigendum":
            raise ApplicationError(
                404,
                "corrigendum_not_found",
                "Not found",
                "Corrigendum document not found.",
            )
        run = self.repository.latest_analysis(document_id)
        if document.extraction_status != "completed" or run is None or run.status != "completed":
            raise ApplicationError(
                409,
                "corrigendum_analysis_incomplete",
                "Conflict",
                "A completed corrigendum analysis is required before confirming no changes.",
            )
        if self.repository.latest_corrigendum_changes(tender_id, document_id):
            raise ApplicationError(
                409,
                "corrigendum_has_changes",
                "Conflict",
                "Review extracted changes individually instead of confirming no changes.",
            )
        if run.no_change_reviewed_at is None:
            run.no_change_reviewed_at = datetime.now(UTC)
        run.review_required = False
        self.session.flush()
        return run

    def _get_pending_change(
        self,
        tender_id: UUID,
        document_id: UUID,
        change_id: UUID,
    ) -> TenderRequirementChange:
        change = self.repository.get_latest_corrigendum_change(
            tender_id,
            document_id,
            change_id,
        )
        if change is None:
            raise ApplicationError(
                404,
                "corrigendum_change_not_found",
                "Not found",
                "Corrigendum change not found.",
            )
        if change.review_status != "pending":
            raise ApplicationError(
                409,
                "corrigendum_change_already_reviewed",
                "Conflict",
                "Only pending corrigendum changes can be edited or reviewed.",
            )
        return change


def _change_record(
    candidate: RequirementChangeCandidate,
    *,
    company_id: UUID,
    tender_id: UUID,
    corrigendum_document_id: UUID,
    analysis_run_id: UUID,
) -> TenderRequirementChange:
    return TenderRequirementChange(
        company_id=company_id,
        tender_id=tender_id,
        corrigendum_document_id=corrigendum_document_id,
        analysis_run_id=analysis_run_id,
        category=candidate.category,
        change_type=candidate.change_type,
        lineage_id=candidate.lineage_id,
        baseline_requirement_id=candidate.baseline_requirement_id,
        baseline_change_id=candidate.baseline_change_id,
        original_wording=candidate.original_wording,
        original_source_document_id=candidate.original_source_document_id,
        original_source_page=candidate.original_source_page,
        amended_wording=candidate.amended_wording,
        source_wording=candidate.source_wording,
        source_page=candidate.source_page,
        change_key=candidate.change_key,
        correction_of_change_id=candidate.correction_of_change_id,
    )


def _normalize_source_text(value: str) -> str:
    return " ".join(value.split())


def run_corrigendum_analysis_job(
    session_factory: sessionmaker[Session],
    company_id: UUID,
    tender_id: UUID,
    document_id: UUID,
    job_id: UUID,
    storage: TenderDocumentStorage,
    *,
    max_pages: int,
    agent: CorrigendumAnalysisAgent | None,
) -> None:
    while True:
        with session_factory() as session:
            job = JobService(session, company_id).claim(
                job_id,
                job_type=CORRIGENDUM_ANALYSIS_JOB_TYPE,
            )
            if job is None:
                return
            repository = TenderRepository(session, company_id)
            document = repository.get_document(tender_id, document_id)
            if document is None or document.current_job_id != job_id:
                JobService(session, company_id).fail(
                    job_id,
                    "corrigendum_not_found",
                    retryable=False,
                )
                session.commit()
                return
            document.extraction_status = "processing"
            document.extraction_error = None
            session.commit()

        try:
            with session_factory() as session:
                CorrigendumAnalysisService(
                    session,
                    company_id,
                    storage,
                    agent=agent,
                    max_pages=max_pages,
                ).process(tender_id, document_id, job_id)
            return
        except TenderProcessingError as exc:
            _record_corrigendum_failure(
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
                "corrigendum_analysis_job_failed",
                extra={"company_id": str(company_id), "job_id": str(job_id)},
            )
            _record_corrigendum_failure(
                session_factory,
                company_id,
                tender_id,
                document_id,
                job_id,
                "corrigendum_processing_failed",
                "Corrigendum processing failed unexpectedly. Check server logs.",
                retryable=True,
            )
            with session_factory() as session:
                job = JobService(session, company_id).get_job(job_id)
                if job.status != "pending":
                    return


def _record_corrigendum_failure(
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
        repository = TenderRepository(session, company_id)
        document = repository.get_document(tender_id, document_id)
        if document is None or document.current_job_id != job_id:
            return
        jobs = JobService(session, company_id)
        job = jobs.get_job(job_id)
        if job.status != "processing":
            return
        jobs.fail(job_id, error_code, retryable=retryable)
        job = jobs.get_job(job_id)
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
