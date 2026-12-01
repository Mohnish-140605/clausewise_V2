from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
import json
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApplicationError
from app.models.company import Company
from app.models.company_evidence import CompanyDocument
from app.models.workflow import WorkflowEvent, WorkflowRun
from app.repositories.tenders import TenderRepository
from app.schemas.workflow import WorkflowStart


class WorkflowRunService:
    def __init__(self, session: Session, company_id: UUID, tender_id: UUID) -> None:
        self.session = session
        self.company_id = company_id
        self.tender_id = tender_id
        self.repository = TenderRepository(session, company_id)

    def start(self, data: WorkflowStart) -> WorkflowRun:
        if self.session.get(Company, self.company_id) is None:
            raise ApplicationError(404, "company_not_found", "Not found", "Company not found.")
        if self.repository.get(self.tender_id) is None:
            raise ApplicationError(404, "tender_not_found", "Not found", "Tender not found.")
        original = self.repository.get_document_by_tender(self.tender_id)
        if original is None:
            raise ApplicationError(
                409,
                "original_tender_required",
                "Conflict",
                "Upload an original tender before starting the workflow.",
            )

        selected_ids = sorted({str(document_id) for document_id in data.company_document_ids})
        if len(selected_ids) != len(data.company_document_ids):
            raise ApplicationError(
                422,
                "duplicate_company_document",
                "Invalid selection",
                "A company evidence document may only be selected once.",
            )
        if selected_ids:
            found = set(
                self.session.scalars(
                    select(CompanyDocument.id).where(
                        CompanyDocument.company_id == self.company_id,
                        CompanyDocument.id.in_([UUID(item) for item in selected_ids]),
                    )
                )
            )
            if found != {UUID(item) for item in selected_ids}:
                raise ApplicationError(
                    404,
                    "company_document_not_found",
                    "Not found",
                    "One or more selected evidence documents do not belong to this company.",
                )

        corrigenda = [
            document
            for document in self.repository.list_documents(self.tender_id)
            if document.document_kind == "corrigendum"
        ]
        fingerprint = sha256(
            json.dumps(
                [
                    str(original.id),
                    [str(document.id) for document in corrigenda],
                    selected_ids,
                ],
                separators=(",", ":"),
            ).encode()
        ).hexdigest()

        existing = self.session.scalar(
            select(WorkflowRun).where(
                WorkflowRun.company_id == self.company_id,
                WorkflowRun.tender_id == self.tender_id,
                WorkflowRun.idempotency_key == data.idempotency_key,
            )
        )
        if existing is not None:
            if existing.input_fingerprint != fingerprint:
                raise ApplicationError(
                    409,
                    "workflow_idempotency_conflict",
                    "Conflict",
                    "The idempotency key was already used for different workflow inputs.",
                )
            return existing

        active = self._active_run()
        if active is not None:
            if active.input_fingerprint == fingerprint:
                return active
            raise ApplicationError(
                409,
                "workflow_already_active",
                "Conflict",
                "Another workflow is active for this company and tender.",
            )

        workflow_id = uuid4()
        run = WorkflowRun(
            id=workflow_id,
            company_id=self.company_id,
            tender_id=self.tender_id,
            thread_id=str(workflow_id),
            idempotency_key=data.idempotency_key,
            input_fingerprint=fingerprint,
            active_key="active",
            status="queued",
            current_stage="validate",
            corrigendum_document_ids=[str(document.id) for document in corrigenda],
            selected_company_document_ids=selected_ids,
            completed_stages=[],
        )
        try:
            with self.session.begin_nested():
                self.session.add(run)
                self.session.flush()
        except IntegrityError:
            active = self._active_run()
            if active is not None and active.input_fingerprint == fingerprint:
                return active
            raise ApplicationError(
                409,
                "workflow_already_active",
                "Conflict",
                "A concurrent workflow request already claimed this company and tender.",
            ) from None
        self._event(run, "workflow_created", "validate", {"fingerprint": fingerprint})
        return run

    def get(self, workflow_id: UUID) -> WorkflowRun:
        run = self.session.scalar(
            select(WorkflowRun).where(
                WorkflowRun.id == workflow_id,
                WorkflowRun.company_id == self.company_id,
                WorkflowRun.tender_id == self.tender_id,
            )
        )
        if run is None:
            raise ApplicationError(404, "workflow_not_found", "Not found", "Workflow not found.")
        return run

    def list(self) -> list[WorkflowRun]:
        return list(
            self.session.scalars(
                select(WorkflowRun)
                .where(
                    WorkflowRun.company_id == self.company_id,
                    WorkflowRun.tender_id == self.tender_id,
                )
                .order_by(WorkflowRun.created_at.desc(), WorkflowRun.id.desc())
            )
        )

    def request_resume(self, workflow_id: UUID) -> WorkflowRun:
        run = self.get(workflow_id)
        lease_is_expired = (
            run.lease_expires_at is None
            or run.lease_expires_at.replace(tzinfo=UTC) < datetime.now(UTC)
        )
        if run.status not in (
            "waiting_for_review",
            "waiting_for_job",
            "queued",
        ) and not (run.status == "running" and lease_is_expired):
            raise ApplicationError(
                409,
                "workflow_not_waiting",
                "Conflict",
                "Only a queued, paused, or stale workflow can be resumed.",
            )
        run.status = "queued"
        run.error_code = None
        run.error_message = None
        self._event(run, "workflow_resume_requested", run.current_stage, {})
        self.session.flush()
        return run

    def request_retry(self, workflow_id: UUID) -> WorkflowRun:
        run = self.get(workflow_id)
        if run.status != "failed":
            raise ApplicationError(
                409,
                "workflow_not_failed",
                "Conflict",
                "Only a failed workflow can be retried.",
            )
        run.retry_count += 1
        run.status = "queued"
        run.error_code = None
        run.error_message = None
        run.completed_at = None
        self._event(run, "workflow_retry_requested", run.current_stage, {
            "retry_count": run.retry_count
        })
        self.session.flush()
        return run

    def active_runs(self) -> list[UUID]:
        now = datetime.now(UTC)
        return list(
            self.session.scalars(
                select(WorkflowRun.id).where(
                    WorkflowRun.status.in_(
                        ("queued", "running", "waiting_for_review", "waiting_for_job")
                    ),
                    (
                        WorkflowRun.lock_token.is_(None)
                        | (WorkflowRun.lease_expires_at < now)
                    ),
                )
            )
        )

    def _active_run(self) -> WorkflowRun | None:
        return self.session.scalar(
            select(WorkflowRun).where(
                WorkflowRun.company_id == self.company_id,
                WorkflowRun.tender_id == self.tender_id,
                WorkflowRun.active_key == "active",
            )
        )

    def _event(
        self,
        run: WorkflowRun,
        event_type: str,
        stage: str | None,
        details: dict[str, object],
    ) -> None:
        self.session.add(
            WorkflowEvent(
                company_id=run.company_id,
                workflow_run_id=run.id,
                event_type=event_type,
                stage=stage,
                details=details,
                created_at=datetime.now(UTC),
            )
        )
