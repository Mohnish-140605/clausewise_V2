import logging
import sqlite3
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Thread
from typing import Any, Callable, Literal
from uuid import UUID, uuid4

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import event, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.agents.company_evidence import CompanyEvidenceInterpreter
from app.agents.corrigendum_analysis import CorrigendumAnalysisAgent, source_text_supports_requirement
from app.agents.tender_analysis import TenderRequirementInterpreter
from app.core.config import Settings
from app.core.errors import ApplicationError
from app.models.company import Company
from app.models.company_evidence import CompanyEvidence
from app.models.job import Job
from app.models.workflow import WorkflowEvent, WorkflowRun
from app.repositories.company_evidence import CompanyEvidenceRepository
from app.repositories.tenders import TenderRepository
from app.services.company_evidence import (
    COMPANY_EVIDENCE_JOB_TYPE,
    run_company_evidence_job,
)
from app.services.compliance import ComplianceAssessmentService
from app.services.corrigenda import (
    CORRIGENDUM_ANALYSIS_JOB_TYPE,
    run_corrigendum_analysis_job,
)
from app.services.jobs import JobService
from app.services.tender_analysis import (
    TENDER_ANALYSIS_JOB_TYPE,
    run_tender_analysis_job,
)
from app.storage.company_documents import CompanyDocumentStorage
from app.storage.tender_documents import TenderDocumentStorage
from app.workflows.state import TenderComplianceState

logger = logging.getLogger("clausewise.workflow")
WORKFLOW_LEASE = timedelta(minutes=30)
WORKFLOW_LEASE_RENEWAL_INTERVAL = WORKFLOW_LEASE / 3
STALE_JOB_AFTER = timedelta(minutes=30)


class WorkflowLeaseLostError(RuntimeError):
    pass


class _WorkflowLease:
    def __init__(self, workflow_id: UUID, token: str) -> None:
        self.workflow_id = workflow_id
        self.token = token
        self.lost = Event()


_active_workflow_lease: ContextVar[_WorkflowLease | None] = ContextVar(
    "active_workflow_lease",
    default=None,
)


def _renew_owned_lease(session: Session, lease: _WorkflowLease) -> None:
    if lease.lost.is_set():
        raise WorkflowLeaseLostError("Workflow execution no longer owns its lease.")
    now = datetime.now(UTC)
    renewed = session.execute(
        update(WorkflowRun)
        .where(
            WorkflowRun.id == lease.workflow_id,
            WorkflowRun.lock_token == lease.token,
            WorkflowRun.lease_expires_at >= now,
        )
        .values(
            lease_expires_at=now + WORKFLOW_LEASE,
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if renewed.rowcount != 1:
        lease.lost.set()
        raise WorkflowLeaseLostError("Workflow execution no longer owns its lease.")


# Fence workflow-owned database writes before they become durable.
@event.listens_for(Session, "before_commit")
def _fence_workflow_session_commit(session: Session) -> None:
    lease = _active_workflow_lease.get()
    if lease is not None:
        _renew_owned_lease(session, lease)


class WorkflowStageError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class TenderComplianceWorkflow:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        app_settings: Settings,
        *,
        tender_analysis_agent: TenderRequirementInterpreter | None,
        corrigendum_analysis_agent: CorrigendumAnalysisAgent | None,
        company_evidence_agent: CompanyEvidenceInterpreter | None,
        checkpointer: SqliteSaver,
    ) -> None:
        self.session_factory = session_factory
        self.settings = app_settings
        self.tender_analysis_agent = tender_analysis_agent
        self.corrigendum_analysis_agent = corrigendum_analysis_agent
        self.company_evidence_agent = company_evidence_agent
        builder = StateGraph(TenderComplianceState)
        builder.add_node("validate", self._guard_node(self._validate))
        builder.add_node("process_original", self._guard_node(self._process_original))
        builder.add_node("review_original", self._guard_node(self._review_original))
        builder.add_node("process_corrigendum", self._guard_node(self._process_corrigendum))
        builder.add_node("review_corrigendum", self._guard_node(self._review_corrigendum))
        builder.add_node("process_evidence", self._guard_node(self._process_evidence))
        builder.add_node("review_evidence", self._guard_node(self._review_evidence))
        builder.add_node("validate_inputs", self._guard_node(self._validate_inputs))
        builder.add_node("assess", self._guard_node(self._assess))
        builder.add_node("finalize", self._guard_node(self._finalize))

        builder.add_edge(START, "validate")
        builder.add_edge("validate", "process_original")
        builder.add_edge("process_original", "review_original")
        builder.add_conditional_edges(
            "review_original",
            self._after_original_review,
            {
                "corrigenda": "process_corrigendum",
                "evidence": "process_evidence",
                "validate": "validate_inputs",
            },
        )
        builder.add_edge("process_corrigendum", "review_corrigendum")
        builder.add_conditional_edges(
            "review_corrigendum",
            self._after_corrigendum_review,
            {
                "next_corrigendum": "process_corrigendum",
                "evidence": "process_evidence",
                "validate": "validate_inputs",
            },
        )
        builder.add_edge("process_evidence", "review_evidence")
        builder.add_conditional_edges(
            "review_evidence",
            self._after_evidence_review,
            {"next_evidence": "process_evidence", "validate": "validate_inputs"},
        )
        builder.add_edge("validate_inputs", "assess")
        builder.add_edge("assess", "finalize")
        builder.add_edge("finalize", END)
        self.graph = builder.compile(checkpointer=checkpointer)

    def initial_state(self, run: WorkflowRun) -> TenderComplianceState:
        return {
            "workflow_id": str(run.id),
            "company_id": str(run.company_id),
            "tender_id": str(run.tender_id),
            "company_document_ids": list(run.selected_company_document_ids),
            "corrigendum_document_ids": list(run.corrigendum_document_ids),
            "corrigendum_index": 0,
            "evidence_index": 0,
            "retry_count": run.retry_count,
            "completed_stages": list(run.completed_stages),
            "assessment_id": str(run.assessment_id) if run.assessment_id else None,
        }

    def execute(self, workflow_id: UUID, *, mode: Literal["start", "resume", "retry", "recover"]) -> None:
        token = str(uuid4())
        now = datetime.now(UTC)
        with self.session_factory() as session:
            acquired = session.execute(
                update(WorkflowRun)
                .where(
                    WorkflowRun.id == workflow_id,
                    WorkflowRun.status.in_(("queued", "running")),
                    or_(
                        WorkflowRun.lock_token.is_(None),
                        WorkflowRun.lease_expires_at.is_(None),
                        WorkflowRun.lease_expires_at < now,
                    ),
                )
                .values(
                    lock_token=token,
                    lease_expires_at=now + WORKFLOW_LEASE,
                    status="running",
                    started_at=func.coalesce(WorkflowRun.started_at, now),
                    error_code=None,
                    error_message=None,
                    updated_at=now,
                )
            )
            if acquired.rowcount != 1:
                session.rollback()
                return
            run = session.get(WorkflowRun, workflow_id)
            if run is None:
                session.rollback()
                return
            config = {"configurable": {"thread_id": run.thread_id}}
            state = self.initial_state(run)
            session.commit()

        lease = _WorkflowLease(workflow_id, token)
        lease_context_token = _active_workflow_lease.set(lease)
        stop_lease_renewal = Event()
        lease_renewal = Thread(
            target=self._renew_lease,
            args=(lease, stop_lease_renewal),
            name=f"workflow-lease-{workflow_id}",
            daemon=True,
        )
        try:
            lease_renewal.start()
            snapshot = self.graph.get_state(config)
            self._assert_lease_owned()
            has_checkpoint = bool(snapshot.values)
            interrupted = any(task.interrupts for task in snapshot.tasks)
            if not has_checkpoint:
                result = self.graph.invoke(state, config=config)
            elif mode == "retry":
                self._assert_lease_owned()
                self.graph.update_state(config, {"retry_count": state["retry_count"]})
                self._assert_lease_owned()
                result = self.graph.invoke(None, config=config)
            elif interrupted:
                result = self.graph.invoke(
                    Command(resume={"source": mode}),
                    config=config,
                )
            else:
                result = self.graph.invoke(None, config=config)
            if result.get("__interrupt__"):
                return
        except ApplicationError as exc:
            self._fail(workflow_id, token, exc.code, exc.detail)
            return
        except WorkflowLeaseLostError:
            logger.warning(
                "workflow_execution_stopped_after_lease_loss",
                extra={"workflow_id": str(workflow_id)},
            )
            return
        except WorkflowStageError as exc:
            self._fail(workflow_id, token, exc.code, exc.message)
            return
        except Exception:
            logger.exception(
                "workflow_execution_failed",
                extra={"workflow_id": str(workflow_id)},
            )
            self._fail(
                workflow_id,
                token,
                "workflow_execution_failed",
                "Workflow execution failed unexpectedly. Retry to resume from its last checkpoint.",
            )
            return
        finally:
            stop_lease_renewal.set()
            if lease_renewal.is_alive():
                lease_renewal.join()
            _active_workflow_lease.reset(lease_context_token)
            with self.session_factory() as session:
                session.execute(
                    update(WorkflowRun)
                    .where(WorkflowRun.id == workflow_id, WorkflowRun.lock_token == token)
                    .values(lock_token=None, lease_expires_at=None, updated_at=datetime.now(UTC))
                )
                session.commit()

    def _guard_node(
        self,
        node: Callable[[TenderComplianceState], dict[str, Any]],
    ) -> Callable[[TenderComplianceState], dict[str, Any]]:
        def guarded(state: TenderComplianceState) -> dict[str, Any]:
            self._assert_lease_owned()
            result = node(state)
            self._assert_lease_owned()
            return result

        return guarded

    def _assert_lease_owned(self) -> None:
        lease = _active_workflow_lease.get()
        if lease is None:
            return
        if lease.lost.is_set():
            raise WorkflowLeaseLostError("Workflow execution no longer owns its lease.")
        with self.session_factory() as session:
            run = session.get(WorkflowRun, lease.workflow_id)
        if run is None or run.lock_token != lease.token or run.lease_expires_at is None:
            lease.lost.set()
            raise WorkflowLeaseLostError("Workflow execution no longer owns its lease.")
        expires_at = run.lease_expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at < datetime.now(UTC):
            lease.lost.set()
            raise WorkflowLeaseLostError("Workflow execution no longer owns its lease.")

    def _renew_lease(self, lease: _WorkflowLease, stop_event: Event) -> None:
        interval = WORKFLOW_LEASE_RENEWAL_INTERVAL.total_seconds()
        while interval > 0 and not stop_event.wait(interval):
            try:
                with self.session_factory() as session:
                    _renew_owned_lease(session, lease)
                    session.commit()
            except WorkflowLeaseLostError:
                logger.warning(
                    "workflow_lease_renewal_lost",
                    extra={"workflow_id": str(lease.workflow_id)},
                )
                return
            except Exception:
                logger.exception(
                    "workflow_lease_renewal_failed",
                    extra={"workflow_id": str(lease.workflow_id)},
                )

    def recoverable_workflows(self) -> list[UUID]:
        now = datetime.now(UTC)
        with self.session_factory() as session:
            return list(
                session.scalars(
                    select(WorkflowRun.id).where(
                        WorkflowRun.status.in_(("queued", "running")),
                        or_(
                            WorkflowRun.lock_token.is_(None),
                            WorkflowRun.lease_expires_at.is_(None),
                            WorkflowRun.lease_expires_at < now,
                        ),
                    )
                )
            )

    def _validate(self, state: TenderComplianceState) -> dict[str, Any]:
        company_id = UUID(state["company_id"])
        tender_id = UUID(state["tender_id"])
        with self.session_factory() as session:
            if session.get(Company, company_id) is None:
                raise ApplicationError(404, "company_not_found", "Not found", "Company not found.")
            repository = TenderRepository(session, company_id)
            if repository.get(tender_id) is None:
                raise ApplicationError(404, "tender_not_found", "Not found", "Tender not found.")
            original = repository.get_document_by_tender(tender_id)
            if original is None:
                raise WorkflowStageError("original_tender_required", "Upload an original tender PDF.")
            for document_id in state["company_document_ids"]:
                if CompanyEvidenceRepository(session, company_id).get_document(UUID(document_id)) is None:
                    raise ApplicationError(
                        404,
                        "company_document_not_found",
                        "Not found",
                        "A selected company evidence document no longer exists.",
                    )
        self._set_stage(state, "validate")
        return {
            "corrigendum_document_ids": state["corrigendum_document_ids"],
            "completed_stages": self._completed(state, "validate"),
        }

    def _process_original(self, state: TenderComplianceState) -> dict[str, Any]:
        self._set_stage(state, "original_analysis")
        with self.session_factory() as session:
            document = TenderRepository(session, UUID(state["company_id"])).get_document_by_tender(
                UUID(state["tender_id"])
            )
            if document is None:
                raise WorkflowStageError("original_tender_required", "Original tender not found.")
            document_id = document.id
        self._process_tender_document(state, document_id, TENDER_ANALYSIS_JOB_TYPE)
        return {"completed_stages": self._completed(state, "original_analysis")}

    def _review_original(self, state: TenderComplianceState) -> dict[str, Any]:
        company_id, tender_id = UUID(state["company_id"]), UUID(state["tender_id"])
        while True:
            with self.session_factory() as session:
                repository = TenderRepository(session, company_id)
                original = repository.get_document_by_tender(tender_id)
                if original is None or original.extraction_status != "completed":
                    raise WorkflowStageError(
                        "original_analysis_incomplete",
                        "The original tender analysis must complete before review.",
                    )
                run = repository.latest_analysis(original.id)
                if run is None or run.status != "completed":
                    raise WorkflowStageError(
                        "original_analysis_incomplete",
                        "The latest original tender analysis did not complete successfully.",
                    )
                requirements = repository.latest_requirements(tender_id)
                pending = [item for item, _ in requirements if item.review_status == "pending"]
                approved = [item for item, _ in requirements if item.review_status == "approved"]
                original_id = original.id
            if not pending:
                break
            self._pause(
                state,
                status="waiting_for_review",
                waiting_for="requirement_review",
                document_id=original_id,
                details={"pending_count": len(pending)},
            )
            interrupt(
                {
                    "action": "review_requirements",
                    "document_id": str(original_id),
                    "pending_count": len(pending),
                }
            )
        if not approved:
            raise WorkflowStageError(
                "no_approved_requirements",
                "Approve at least one source-supported original requirement to continue.",
            )
        self._clear_wait(self._workflow_id(state))
        return {"completed_stages": self._completed(state, "original_review")}

    def _process_corrigendum(self, state: TenderComplianceState) -> dict[str, Any]:
        index = state["corrigendum_index"]
        document_id = UUID(state["corrigendum_document_ids"][index])
        self._set_stage(state, f"corrigendum_{index + 1}_analysis")
        self._process_tender_document(state, document_id, CORRIGENDUM_ANALYSIS_JOB_TYPE)
        return {"completed_stages": self._completed(state, f"corrigendum_{index + 1}_analysis")}

    def _review_corrigendum(self, state: TenderComplianceState) -> dict[str, Any]:
        index = state["corrigendum_index"]
        document_id = UUID(state["corrigendum_document_ids"][index])
        company_id, tender_id = UUID(state["company_id"]), UUID(state["tender_id"])
        while True:
            with self.session_factory() as session:
                repository = TenderRepository(session, company_id)
                document = repository.get_document(tender_id, document_id)
                run = repository.latest_analysis(document_id)
                if document is None or run is None or document.extraction_status != "completed":
                    raise WorkflowStageError(
                        "corrigendum_analysis_incomplete",
                        "The corrigendum analysis did not complete successfully.",
                    )
                changes = repository.latest_corrigendum_changes(tender_id, document_id)
                pending = [item for item in changes if item.review_status == "pending"]
                no_change_confirmed = run.no_change_reviewed_at is not None
                sequence_number = document.sequence_number
            if pending:
                self._pause(
                    state,
                    status="waiting_for_review",
                    waiting_for="corrigendum_review",
                    document_id=document_id,
                    details={"pending_count": len(pending), "sequence_number": sequence_number},
                )
                interrupt(
                    {
                        "action": "review_corrigendum_changes",
                        "document_id": str(document_id),
                        "sequence_number": sequence_number,
                        "pending_count": len(pending),
                    }
                )
                continue
            if not changes and not no_change_confirmed:
                self._pause(
                    state,
                    status="waiting_for_review",
                    waiting_for="confirm_no_changes",
                    document_id=document_id,
                    details={"sequence_number": sequence_number},
                )
                interrupt(
                    {
                        "action": "confirm_no_changes",
                        "document_id": str(document_id),
                        "sequence_number": sequence_number,
                    }
                )
                continue
            break
        self._clear_wait(self._workflow_id(state))
        return {
            "corrigendum_index": index + 1,
            "completed_stages": self._completed(state, f"corrigendum_{index + 1}_review"),
        }

    def _process_evidence(self, state: TenderComplianceState) -> dict[str, Any]:
        index = state["evidence_index"]
        document_id = UUID(state["company_document_ids"][index])
        self._set_stage(state, f"evidence_{index + 1}_extraction")
        self._process_company_document(state, document_id)
        return {"completed_stages": self._completed(state, f"evidence_{index + 1}_extraction")}

    def _review_evidence(self, state: TenderComplianceState) -> dict[str, Any]:
        index = state["evidence_index"]
        document_id = UUID(state["company_document_ids"][index])
        company_id = UUID(state["company_id"])
        while True:
            with self.session_factory() as session:
                document = CompanyEvidenceRepository(session, company_id).get_document(document_id)
                if document is None or document.extraction_status != "completed":
                    raise WorkflowStageError(
                        "company_evidence_incomplete",
                        "The selected company document did not complete processing.",
                    )
                pending = list(
                    session.scalars(
                        select(CompanyEvidence.id).where(
                            CompanyEvidence.company_id == company_id,
                            CompanyEvidence.document_id == document_id,
                            CompanyEvidence.review_status == "pending",
                        )
                    )
                )
            if not pending:
                break
            self._pause(
                state,
                status="waiting_for_review",
                waiting_for="evidence_review",
                document_id=document_id,
                details={"pending_count": len(pending)},
            )
            interrupt(
                {
                    "action": "review_company_evidence",
                    "document_id": str(document_id),
                    "pending_count": len(pending),
                }
            )
        self._clear_wait(self._workflow_id(state))
        return {
            "evidence_index": index + 1,
            "completed_stages": self._completed(state, f"evidence_{index + 1}_review"),
        }

    def _validate_inputs(self, state: TenderComplianceState) -> dict[str, Any]:
        company_id, tender_id = UUID(state["company_id"]), UUID(state["tender_id"])
        with self.session_factory() as session:
            repository = TenderRepository(session, company_id)
            approved_requirements = repository.latest_requirements(
                tender_id,
                approved_only=True,
            )
            unsupported_requirements = [
                requirement
                for requirement, _ in approved_requirements
                if not source_text_supports_requirement(
                    requirement.reviewed_wording or requirement.original_wording,
                    requirement.original_wording,
                )
            ]
            approved_changes = repository.approved_requirement_changes(tender_id)
            supported_corrections = {
                change.correction_of_change_id
                for change, _, _ in approved_changes
                if change.correction_of_change_id is not None
                and change.change_type != "removed"
                and source_text_supports_requirement(
                    change.reviewed_wording or change.amended_wording or "",
                    change.source_wording,
                )
            }
            unsupported_amendments = [
                change
                for change, _, _ in approved_changes
                if change.change_type in ("added", "modified")
                and not source_text_supports_requirement(
                    change.reviewed_wording or change.amended_wording or "",
                    change.source_wording,
                )
                and change.id not in supported_corrections
            ]
            selected_ids = [UUID(item) for item in state["company_document_ids"]]
            unprocessed = [
                document_id
                for document_id in selected_ids
                if (
                    (document := CompanyEvidenceRepository(session, company_id).get_document(document_id))
                    is None
                    or document.extraction_status != "completed"
                )
            ]
        if unsupported_requirements or unsupported_amendments:
            raise WorkflowStageError(
                "unsupported_approved_requirement",
                "An approved tender requirement or amendment is not supported by its cited "
                "source. Correct it through the human review workflow before assessment.",
            )
        if unprocessed:
            raise WorkflowStageError(
                "selected_evidence_not_processed",
                "A selected company evidence document is not fully processed.",
            )
        self._set_stage(state, "source_validation")
        return {"completed_stages": self._completed(state, "source_validation")}

    def _assess(self, state: TenderComplianceState) -> dict[str, Any]:
        with self.session_factory() as session:
            service = ComplianceAssessmentService(
                session,
                UUID(state["company_id"]),
                UUID(state["tender_id"]),
            )
            assessment = service.create(workflow_run_id=UUID(state["workflow_id"]))
        return {
            "assessment_id": str(assessment.id),
            "completed_stages": self._completed(state, "compliance_assessment"),
        }

    def _finalize(self, state: TenderComplianceState) -> dict[str, Any]:
        workflow_id = self._workflow_id(state)
        with self.session_factory() as session:
            run = session.get(WorkflowRun, workflow_id)
            if run is None:
                raise WorkflowStageError("workflow_not_found", "Workflow record was not found.")
            run.status = "completed"
            run.current_stage = "completed"
            run.waiting_for = None
            run.waiting_document_id = None
            run.waiting_job_id = None
            run.assessment_id = UUID(state["assessment_id"]) if state["assessment_id"] else None
            run.active_key = None
            run.completed_at = datetime.now(UTC)
            run.completed_stages = list(state["completed_stages"])
            session.add(
                WorkflowEvent(
                    company_id=run.company_id,
                    workflow_run_id=run.id,
                    event_type="workflow_completed",
                    stage="completed",
                    details={"assessment_id": str(run.assessment_id)},
                )
            )
            session.commit()
        return {"completed_stages": state["completed_stages"]}

    def _process_tender_document(
        self,
        state: TenderComplianceState,
        document_id: UUID,
        job_type: str,
    ) -> None:
        company_id = UUID(state["company_id"])
        tender_id = UUID(state["tender_id"])
        while True:
            with self.session_factory() as session:
                repository = TenderRepository(session, company_id)
                document = repository.get_document(tender_id, document_id)
                if document is None:
                    raise WorkflowStageError(
                        "tender_document_not_found",
                        "A tender document required by this workflow no longer exists.",
                    )
                if document.extraction_status == "completed":
                    return
                if document.extraction_status == "needs_ocr":
                    raise WorkflowStageError(
                        "document_needs_ocr",
                        "A selected tender PDF needs OCR and cannot be processed automatically.",
                    )
                job = session.get(Job, document.current_job_id) if document.current_job_id else None
                if job is not None and job.job_type != job_type:
                    raise WorkflowStageError(
                        "document_job_type_mismatch",
                        "A tender document is linked to a processing job of the wrong type.",
                    )
                if job is not None and job.status == "processing":
                    if job.started_at and job.started_at < datetime.now(UTC) - STALE_JOB_AFTER:
                        JobService(session, company_id).fail(
                            job.id,
                            "worker_lost",
                            retryable=False,
                        )
                        document.extraction_status = "failed"
                        document.extraction_error = (
                            "The processing worker stopped responding. Retry the workflow."
                        )
                        session.commit()
                        job = session.get(Job, job.id)
                    else:
                        self._pause(
                            state,
                            status="waiting_for_job",
                            waiting_for="document_processing",
                            document_id=document_id,
                            job_id=job.id,
                            details={"job_type": job_type},
                        )
                        interrupt(
                            {
                                "action": "wait_for_document_processing",
                                "document_id": str(document_id),
                            }
                        )
                        continue
                if job is None or job.status == "failed":
                    if job is not None and state["retry_count"] == 0:
                        raise WorkflowStageError(
                            job.error_code or "document_processing_failed",
                            "A required tender document failed processing. Retry the workflow.",
                        )
                    job = self._new_job(
                        session,
                        company_id,
                        job_type,
                        {
                            "tender_id": str(tender_id),
                            "document_id": str(document_id),
                        },
                        state,
                        document_id,
                    )
                    document.current_job_id = job.id
                    document.extraction_status = "pending"
                    document.extraction_error = None
                    session.commit()
                job_id = job.id
                if job.status == "completed":
                    raise WorkflowStageError(
                        "document_job_inconsistent",
                        "The document job completed without a completed document result.",
                    )

            if job_type == TENDER_ANALYSIS_JOB_TYPE:
                run_tender_analysis_job(
                    self.session_factory,
                    company_id,
                    tender_id,
                    document_id,
                    job_id,
                    TenderDocumentStorage(self.settings.tender_document_storage_dir),
                    max_pages=self.settings.tender_pdf_max_pages,
                    agent=self.tender_analysis_agent,
                )
            else:
                run_corrigendum_analysis_job(
                    self.session_factory,
                    company_id,
                    tender_id,
                    document_id,
                    job_id,
                    TenderDocumentStorage(self.settings.tender_document_storage_dir),
                    max_pages=self.settings.tender_pdf_max_pages,
                    agent=self.corrigendum_analysis_agent,
                )
            with self.session_factory() as session:
                document = TenderRepository(session, company_id).get_document(
                    tender_id,
                    document_id,
                )
                job = JobService(session, company_id).get_job(job_id)
                if document and document.extraction_status == "completed" and job.status == "completed":
                    return
                if job.status == "pending":
                    raise WorkflowStageError(
                        job.error_code or "document_processing_not_claimed",
                        "The required tender document processing job could not be claimed.",
                    )
                if job.status == "processing":
                    self._pause(
                        state,
                        status="waiting_for_job",
                        waiting_for="document_processing",
                        document_id=document_id,
                        job_id=job_id,
                        details={"job_type": job_type},
                    )
                    interrupt(
                        {
                            "action": "wait_for_document_processing",
                            "document_id": str(document_id),
                        }
                    )
                if job.status == "failed":
                    raise WorkflowStageError(
                        job.error_code or "document_processing_failed",
                        "A required tender document failed processing. Retry the workflow.",
                    )

    def _process_company_document(
        self,
        state: TenderComplianceState,
        document_id: UUID,
    ) -> None:
        company_id = UUID(state["company_id"])
        while True:
            with self.session_factory() as session:
                repository = CompanyEvidenceRepository(session, company_id)
                document = repository.get_document(document_id)
                if document is None:
                    raise WorkflowStageError(
                        "company_document_not_found",
                        "A selected company evidence document no longer exists.",
                    )
                if document.extraction_status == "completed":
                    return
                if document.extraction_status == "needs_ocr":
                    raise WorkflowStageError(
                        "document_needs_ocr",
                        "A selected company document needs OCR and cannot be processed automatically.",
                    )
                job = session.get(Job, document.current_job_id) if document.current_job_id else None
                if job is not None and job.job_type != COMPANY_EVIDENCE_JOB_TYPE:
                    raise WorkflowStageError(
                        "document_job_type_mismatch",
                        "A company document is linked to a processing job of the wrong type.",
                    )
                if job is not None and job.status == "processing":
                    if job.started_at and job.started_at < datetime.now(UTC) - STALE_JOB_AFTER:
                        JobService(session, company_id).fail(
                            job.id,
                            "worker_lost",
                            retryable=False,
                        )
                        document.extraction_status = "failed"
                        document.extraction_error = (
                            "The processing worker stopped responding. Retry the workflow."
                        )
                        session.commit()
                        job = session.get(Job, job.id)
                    else:
                        self._pause(
                            state,
                            status="waiting_for_job",
                            waiting_for="document_processing",
                            document_id=document_id,
                            job_id=job.id,
                            details={"job_type": COMPANY_EVIDENCE_JOB_TYPE},
                        )
                        interrupt(
                            {
                                "action": "wait_for_document_processing",
                                "document_id": str(document_id),
                            }
                        )
                        continue
                if job is None or job.status == "failed":
                    if job is not None and state["retry_count"] == 0:
                        raise WorkflowStageError(
                            job.error_code or "company_evidence_processing_failed",
                            "A selected company evidence document failed processing. Retry the workflow.",
                        )
                    job = self._new_job(
                        session,
                        company_id,
                        COMPANY_EVIDENCE_JOB_TYPE,
                        {"document_id": str(document_id)},
                        state,
                        document_id,
                    )
                    document.current_job_id = job.id
                    document.extraction_status = "pending"
                    document.extraction_error = None
                    session.commit()
                job_id = job.id
                if job.status == "completed":
                    raise WorkflowStageError(
                        "document_job_inconsistent",
                        "The evidence job completed without a completed document result.",
                    )

            run_company_evidence_job(
                self.session_factory,
                company_id,
                document_id,
                job_id,
                CompanyDocumentStorage(self.settings.company_document_storage_dir),
                agent=self.company_evidence_agent,
                max_pages=self.settings.tender_pdf_max_pages,
            )
            with self.session_factory() as session:
                document = CompanyEvidenceRepository(session, company_id).get_document(document_id)
                job = JobService(session, company_id).get_job(job_id)
                if document and document.extraction_status == "completed" and job.status == "completed":
                    return
                if job.status == "pending":
                    raise WorkflowStageError(
                        job.error_code or "company_evidence_processing_not_claimed",
                        "The selected company document processing job could not be claimed.",
                    )
                if job.status == "processing":
                    self._pause(
                        state,
                        status="waiting_for_job",
                        waiting_for="document_processing",
                        document_id=document_id,
                        job_id=job_id,
                        details={"job_type": COMPANY_EVIDENCE_JOB_TYPE},
                    )
                    interrupt(
                        {
                            "action": "wait_for_document_processing",
                            "document_id": str(document_id),
                        }
                    )
                if job.status == "failed":
                    raise WorkflowStageError(
                        job.error_code or "company_evidence_processing_failed",
                        "A selected company evidence document failed processing. Retry the workflow.",
                    )

    def _new_job(
        self,
        session: Session,
        company_id: UUID,
        job_type: str,
        payload: dict[str, str],
        state: TenderComplianceState,
        document_id: UUID,
    ) -> Job:
        job = JobService(session, company_id).enqueue(
            job_type=job_type,
            payload=payload,
            idempotency_key=(
                f"workflow:{state['workflow_id']}:{document_id}:retry:{state['retry_count']}"
            ),
        )
        return job

    def _after_original_review(self, state: TenderComplianceState) -> str:
        if state["corrigendum_document_ids"]:
            return "corrigenda"
        return "evidence" if state["company_document_ids"] else "validate"

    def _after_corrigendum_review(self, state: TenderComplianceState) -> str:
        if state["corrigendum_index"] < len(state["corrigendum_document_ids"]):
            return "next_corrigendum"
        return "evidence" if state["company_document_ids"] else "validate"

    def _after_evidence_review(self, state: TenderComplianceState) -> str:
        return (
            "next_evidence"
            if state["evidence_index"] < len(state["company_document_ids"])
            else "validate"
        )

    def _set_stage(self, state: TenderComplianceState, stage: str) -> None:
        with self.session_factory() as session:
            run = session.get(WorkflowRun, self._workflow_id(state))
            if run is None:
                raise WorkflowStageError("workflow_not_found", "Workflow record was not found.")
            run.current_stage = stage
            session.add(
                WorkflowEvent(
                    company_id=run.company_id,
                    workflow_run_id=run.id,
                    event_type="stage_started",
                    stage=stage,
                    details={},
                )
            )
            session.commit()

    def _completed(self, state: TenderComplianceState, stage: str) -> list[str]:
        stages = list(dict.fromkeys([*state["completed_stages"], stage]))
        with self.session_factory() as session:
            run = session.get(WorkflowRun, self._workflow_id(state))
            if run is None:
                raise WorkflowStageError("workflow_not_found", "Workflow record was not found.")
            run.completed_stages = stages
            run.current_stage = stage
            run.waiting_for = None
            run.waiting_document_id = None
            run.waiting_job_id = None
            session.add(
                WorkflowEvent(
                    company_id=run.company_id,
                    workflow_run_id=run.id,
                    event_type="stage_completed",
                    stage=stage,
                    details={},
                )
            )
            session.commit()
        return stages

    def _pause(
        self,
        state: TenderComplianceState,
        *,
        status: Literal["waiting_for_review", "waiting_for_job"],
        waiting_for: str,
        document_id: UUID,
        details: dict[str, object],
        job_id: UUID | None = None,
    ) -> None:
        with self.session_factory() as session:
            run = session.get(WorkflowRun, self._workflow_id(state))
            if run is None:
                raise WorkflowStageError("workflow_not_found", "Workflow record was not found.")
            run.status = status
            run.current_stage = waiting_for
            run.waiting_for = waiting_for
            run.waiting_document_id = document_id
            run.waiting_job_id = job_id
            session.add(
                WorkflowEvent(
                    company_id=run.company_id,
                    workflow_run_id=run.id,
                    event_type="workflow_paused",
                    stage=waiting_for,
                    details=details,
                )
            )
            session.commit()

    def _clear_wait(self, workflow_id: UUID) -> None:
        with self.session_factory() as session:
            run = session.get(WorkflowRun, workflow_id)
            if run is not None:
                run.waiting_for = None
                run.waiting_document_id = None
                run.waiting_job_id = None
                run.status = "running"
                session.commit()

    def _fail(self, workflow_id: UUID, token: str, code: str, message: str) -> None:
        with self.session_factory() as session:
            run = session.get(WorkflowRun, workflow_id)
            if run is None or run.lock_token != token:
                return
            run.status = "failed"
            run.error_code = code
            run.error_message = message[:2000]
            run.waiting_for = None
            run.waiting_document_id = None
            run.waiting_job_id = None
            run.completed_at = datetime.now(UTC)
            session.add(
                WorkflowEvent(
                    company_id=run.company_id,
                    workflow_run_id=run.id,
                    event_type="workflow_failed",
                    stage=run.current_stage,
                    details={"error_code": code},
                )
            )
            try:
                session.commit()
            except WorkflowLeaseLostError:
                logger.warning(
                    "workflow_failure_not_recorded_after_lease_loss",
                    extra={"workflow_id": str(workflow_id)},
                )

    @staticmethod
    def _workflow_id(state: TenderComplianceState) -> UUID:
        return UUID(state["workflow_id"])


def build_checkpoint_saver(database_path: Path) -> tuple[SqliteSaver, sqlite3.Connection]:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(database_path), check_same_thread=False)
    serializer = JsonPlusSerializer(allowed_msgpack_modules=[])
    checkpointer = SqliteSaver(connection, serde=serializer)
    checkpointer.setup()
    return checkpointer, connection


def is_interrupted(snapshot: Any) -> bool:
    return any(task.interrupts for task in snapshot.tasks)


def resume_workflows_for_job(
    session_factory: sessionmaker[Session],
    runner: TenderComplianceWorkflow,
    job_id: UUID,
) -> None:
    with session_factory() as session:
        runs = list(
            session.scalars(
                select(WorkflowRun).where(
                    WorkflowRun.status == "waiting_for_job",
                    WorkflowRun.waiting_job_id == job_id,
                )
            )
        )
        for run in runs:
            run.status = "queued"
            session.add(
                WorkflowEvent(
                    company_id=run.company_id,
                    workflow_run_id=run.id,
                    event_type="workflow_resume_requested",
                    stage=run.current_stage,
                    details={"source": "job_completed"},
                )
            )
        workflow_ids = [run.id for run in runs]
        session.commit()
    for workflow_id in workflow_ids:
        runner.execute(workflow_id, mode="resume")


def resume_workflows_for_review(
    session_factory: sessionmaker[Session],
    runner: TenderComplianceWorkflow,
    company_id: UUID,
    *,
    tender_id: UUID | None = None,
    document_id: UUID | None = None,
    decision: Literal["approved", "rejected", "confirmed_no_changes"] | None = None,
) -> None:
    statement = select(WorkflowRun).where(
        WorkflowRun.company_id == company_id,
        WorkflowRun.status == "waiting_for_review",
    )
    if tender_id is not None:
        statement = statement.where(WorkflowRun.tender_id == tender_id)
    if document_id is not None:
        statement = statement.where(WorkflowRun.waiting_document_id == document_id)
    with session_factory() as session:
        runs = list(session.scalars(statement))
        for run in runs:
            run.status = "queued"
            details: dict[str, object] = {"source": "human_review"}
            if decision is not None:
                details["decision"] = decision
            session.add(
                WorkflowEvent(
                    company_id=run.company_id,
                    workflow_run_id=run.id,
                    event_type="workflow_resume_requested",
                    stage=run.current_stage,
                    details=details,
                )
            )
        workflow_ids = [run.id for run in runs]
        session.commit()
    for workflow_id in workflow_ids:
        runner.execute(workflow_id, mode="resume")
