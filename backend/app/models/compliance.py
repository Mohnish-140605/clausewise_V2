from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ComplianceAssessment(Base):
    __tablename__ = "compliance_assessments"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_compliance_assessments_company_id_id"),
        CheckConstraint(
            "outcome IN ('compliant', 'partially_compliant', 'non_compliant', "
            "'insufficient_evidence', 'requires_review')",
            name="ck_compliance_assessments_outcome",
        ),
        CheckConstraint(
            "result_count > 0",
            name="ck_compliance_assessments_result_count_positive",
        ),
        ForeignKeyConstraint(
            ["company_id", "tender_id"],
            ["tenders.company_id", "tenders.id"],
            ondelete="CASCADE",
            name="fk_compliance_assessments_company_tender",
        ),
        ForeignKeyConstraint(
            ["company_id", "workflow_run_id"],
            ["workflow_runs.company_id", "workflow_runs.id"],
            ondelete="RESTRICT",
            name="fk_compliance_assessments_company_workflow",
        ),
        UniqueConstraint(
            "company_id",
            "workflow_run_id",
            name="uq_compliance_assessments_workflow",
        ),
        Index(
            "ix_compliance_assessments_company_tender_created",
            "company_id",
            "tender_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    tender_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    workflow_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    result_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class ComplianceAssessmentItem(Base):
    __tablename__ = "compliance_assessment_items"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_compliance_assessment_items_company_id_id"),
        UniqueConstraint(
            "assessment_id",
            "ordinal",
            name="uq_compliance_assessment_items_assessment_ordinal",
        ),
        CheckConstraint(
            "requirement_version_kind IN ('requirement', 'change')",
            name="ck_compliance_assessment_items_version_kind",
        ),
        CheckConstraint(
            "outcome IN ('compliant', 'partially_compliant', 'non_compliant', "
            "'insufficient_evidence', 'requires_review')",
            name="ck_compliance_assessment_items_outcome",
        ),
        CheckConstraint(
            "source_support_status IN ('verified', 'insufficient')",
            name="ck_compliance_assessment_items_source_support",
        ),
        CheckConstraint("ordinal >= 0", name="ck_compliance_assessment_items_ordinal"),
        CheckConstraint(
            "requirement_source_page > 0",
            name="ck_compliance_assessment_items_source_page",
        ),
        ForeignKeyConstraint(
            ["company_id", "assessment_id"],
            ["compliance_assessments.company_id", "compliance_assessments.id"],
            ondelete="CASCADE",
            name="fk_compliance_assessment_items_company_assessment",
        ),
        ForeignKeyConstraint(
            ["company_id", "requirement_source_document_id"],
            ["tender_documents.company_id", "tender_documents.id"],
            ondelete="RESTRICT",
            name="fk_compliance_assessment_items_requirement_source",
        ),
        Index(
            "ix_compliance_assessment_items_company_assessment",
            "company_id",
            "assessment_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    assessment_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    requirement_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    requirement_version_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    requirement_lineage_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    requirement_wording: Mapped[str] = mapped_column(Text, nullable=False)
    requirement_source_document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    requirement_source_document: Mapped[str] = mapped_column(String(255), nullable=False)
    requirement_source_page: Mapped[int] = mapped_column(Integer, nullable=False)
    requirement_source_wording: Mapped[str] = mapped_column(Text, nullable=False)
    source_support_status: Mapped[str] = mapped_column(String(20), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    comparison: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
