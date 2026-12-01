from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    JSON,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_workflow_runs_company_id_id"),
        CheckConstraint(
            "status IN ('queued', 'running', 'waiting_for_review', 'waiting_for_job', "
            "'failed', 'completed')",
            name="ck_workflow_runs_status",
        ),
        UniqueConstraint(
            "company_id",
            "tender_id",
            "idempotency_key",
            name="uq_workflow_runs_idempotency",
        ),
        UniqueConstraint("company_id", "tender_id", "active_key", name="uq_workflow_runs_active"),
        UniqueConstraint("thread_id", name="uq_workflow_runs_thread"),
        ForeignKeyConstraint(
            ["company_id", "tender_id"],
            ["tenders.company_id", "tenders.id"],
            ondelete="CASCADE",
            name="fk_workflow_runs_company_tender",
        ),
        Index(
            "ix_workflow_runs_company_tender_status",
            "company_id",
            "tender_id",
            "status",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    tender_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    thread_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    active_key: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    current_stage: Mapped[str] = mapped_column(String(80), nullable=False, default="validate")
    waiting_for: Mapped[str | None] = mapped_column(String(80), nullable=True)
    waiting_document_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    waiting_job_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    corrigendum_document_ids: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    selected_company_document_ids: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    completed_stages: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    retry_count: Mapped[int] = mapped_column(nullable=False, default=0)
    assessment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    lock_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowEvent(Base):
    __tablename__ = "workflow_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "workflow_run_id"],
            ["workflow_runs.company_id", "workflow_runs.id"],
            ondelete="CASCADE",
            name="fk_workflow_events_company_run",
        ),
        Index("ix_workflow_events_run_created", "company_id", "workflow_run_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    workflow_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    stage: Mapped[str | None] = mapped_column(String(80), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
