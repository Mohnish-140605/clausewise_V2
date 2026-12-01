from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Tender(Base):
    __tablename__ = "tenders"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_tenders_company_id_id"),
        Index("ix_tenders_company_created", "company_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    tender_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    procuring_entity: Mapped[str | None] = mapped_column(String(250), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class TenderDocument(Base):
    __tablename__ = "tender_documents"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_tender_documents_company_id_id"),
        UniqueConstraint(
            "company_id",
            "tender_id",
            "sequence_number",
            name="uq_tender_documents_tender_sequence",
        ),
        CheckConstraint(
            "document_kind IN ('original', 'corrigendum')",
            name="ck_tender_documents_kind",
        ),
        CheckConstraint("sequence_number >= 0", name="ck_tender_documents_sequence_nonnegative"),
        CheckConstraint(
            "extraction_status IN "
            "('pending', 'processing', 'completed', 'needs_ocr', 'failed')",
            name="ck_tender_documents_extraction_status",
        ),
        CheckConstraint("size_bytes > 0", name="ck_tender_documents_size_positive"),
        CheckConstraint(
            "page_count IS NULL OR page_count >= 0",
            name="ck_tender_documents_page_count_nonnegative",
        ),
        ForeignKeyConstraint(
            ["company_id", "tender_id"],
            ["tenders.company_id", "tenders.id"],
            ondelete="CASCADE",
            name="fk_tender_documents_company_tender",
        ),
        Index("ix_tender_documents_company_tender", "company_id", "tender_id"),
        Index(
            "uq_tender_documents_original_per_tender",
            "company_id",
            "tender_id",
            unique=True,
            sqlite_where=text("document_kind = 'original'"),
            postgresql_where=text("document_kind = 'original'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    tender_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="original")
    sequence_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    extraction_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending"
    )
    extraction_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_job_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class TenderAnalysisRun(Base):
    __tablename__ = "tender_analysis_runs"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_tender_analysis_runs_job_id"),
        UniqueConstraint("company_id", "id", name="uq_tender_analysis_runs_company_id_id"),
        CheckConstraint(
            "status IN ('processing', 'completed', 'needs_ocr', 'failed')",
            name="ck_tender_analysis_runs_status",
        ),
        ForeignKeyConstraint(
            ["company_id", "tender_id"],
            ["tenders.company_id", "tenders.id"],
            ondelete="CASCADE",
            name="fk_tender_analysis_runs_company_tender",
        ),
        ForeignKeyConstraint(
            ["company_id", "document_id"],
            ["tender_documents.company_id", "tender_documents.id"],
            ondelete="CASCADE",
            name="fk_tender_analysis_runs_company_document",
        ),
        Index("ix_tender_analysis_runs_document_created", "document_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    tender_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    job_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="processing")
    findings: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_required: Mapped[bool] = mapped_column(nullable=False, default=True)
    no_change_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    no_requirements_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TenderRequirement(Base):
    __tablename__ = "tender_requirements"
    __table_args__ = (
        CheckConstraint(
            "category IN "
            "('eligibility', 'financial', 'technical', 'experience', "
            "'certificate', 'supporting_document', 'deadline')",
            name="ck_tender_requirements_category",
        ),
        CheckConstraint("source_page > 0", name="ck_tender_requirements_source_page_positive"),
        CheckConstraint(
            "extraction_method IN ('rule_based', 'llm')",
            name="ck_tender_requirements_extraction_method",
        ),
        CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected')",
            name="ck_tender_requirements_review_status",
        ),
        UniqueConstraint("company_id", "id", name="uq_tender_requirements_company_id_id"),
        ForeignKeyConstraint(
            ["company_id", "tender_id"],
            ["tenders.company_id", "tenders.id"],
            ondelete="CASCADE",
            name="fk_tender_requirements_company_tender",
        ),
        ForeignKeyConstraint(
            ["company_id", "document_id"],
            ["tender_documents.company_id", "tender_documents.id"],
            ondelete="CASCADE",
            name="fk_tender_requirements_company_document",
        ),
        ForeignKeyConstraint(
            ["company_id", "analysis_run_id"],
            ["tender_analysis_runs.company_id", "tender_analysis_runs.id"],
            ondelete="CASCADE",
            name="fk_tender_requirements_company_analysis_run",
        ),
        UniqueConstraint(
            "document_id",
            "category",
            "source_page",
            "content_hash",
            name="uq_tender_requirements_document_source",
        ),
        Index("ix_tender_requirements_tender_run", "company_id", "tender_id", "analysis_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    tender_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    original_wording: Mapped[str] = mapped_column(Text, nullable=False)
    source_page: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    extraction_method: Mapped[str] = mapped_column(
        String(30), nullable=False, default="rule_based"
    )
    reviewed_wording: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class TenderRequirementChange(Base):
    __tablename__ = "tender_requirement_changes"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_tender_requirement_changes_company_id_id"),
        UniqueConstraint(
            "corrigendum_document_id",
            "change_key",
            name="uq_tender_requirement_changes_document_key",
        ),
        CheckConstraint(
            "category IN "
            "('eligibility', 'financial', 'technical', 'experience', "
            "'certificate', 'supporting_document', 'deadline')",
            name="ck_tender_requirement_changes_category",
        ),
        CheckConstraint(
            "change_type IN ('added', 'modified', 'removed')",
            name="ck_tender_requirement_changes_type",
        ),
        CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected')",
            name="ck_tender_requirement_changes_review_status",
        ),
        CheckConstraint("source_page > 0", name="ck_tender_requirement_changes_source_page_positive"),
        CheckConstraint(
            "original_source_page IS NULL OR original_source_page > 0",
            name="ck_tender_requirement_changes_original_page_positive",
        ),
        CheckConstraint(
            "(change_type = 'added' AND baseline_requirement_id IS NULL "
            "AND baseline_change_id IS NULL AND original_wording IS NULL "
            "AND original_source_document_id IS NULL AND original_source_page IS NULL) "
            "OR (change_type IN ('modified', 'removed') AND "
            "((baseline_requirement_id IS NOT NULL AND baseline_change_id IS NULL) OR "
            "(baseline_requirement_id IS NULL AND baseline_change_id IS NOT NULL)) "
            "AND original_wording IS NOT NULL AND original_source_document_id IS NOT NULL "
            "AND original_source_page IS NOT NULL)",
            name="ck_tender_requirement_changes_baseline",
        ),
        CheckConstraint(
            "(change_type = 'removed' AND amended_wording IS NULL) OR "
            "(change_type IN ('added', 'modified') AND amended_wording IS NOT NULL)",
            name="ck_tender_requirement_changes_amended_wording",
        ),
        ForeignKeyConstraint(
            ["company_id", "tender_id"],
            ["tenders.company_id", "tenders.id"],
            ondelete="CASCADE",
            name="fk_tender_requirement_changes_company_tender",
        ),
        ForeignKeyConstraint(
            ["company_id", "corrigendum_document_id"],
            ["tender_documents.company_id", "tender_documents.id"],
            ondelete="CASCADE",
            name="fk_tender_requirement_changes_company_document",
        ),
        ForeignKeyConstraint(
            ["company_id", "analysis_run_id"],
            ["tender_analysis_runs.company_id", "tender_analysis_runs.id"],
            ondelete="CASCADE",
            name="fk_tender_requirement_changes_company_analysis_run",
        ),
        ForeignKeyConstraint(
            ["company_id", "original_source_document_id"],
            ["tender_documents.company_id", "tender_documents.id"],
            ondelete="RESTRICT",
            name="fk_tender_requirement_changes_company_original_source",
        ),
        ForeignKeyConstraint(
            ["company_id", "baseline_requirement_id"],
            ["tender_requirements.company_id", "tender_requirements.id"],
            ondelete="RESTRICT",
            name="fk_tender_requirement_changes_company_baseline_requirement",
        ),
        ForeignKeyConstraint(
            ["company_id", "baseline_change_id"],
            ["tender_requirement_changes.company_id", "tender_requirement_changes.id"],
            ondelete="RESTRICT",
            name="fk_tender_requirement_changes_company_baseline_change",
        ),
        ForeignKeyConstraint(
            ["company_id", "correction_of_change_id"],
            ["tender_requirement_changes.company_id", "tender_requirement_changes.id"],
            ondelete="RESTRICT",
            name="fk_tender_requirement_changes_company_correction_parent",
        ),
        Index(
            "ix_tender_requirement_changes_tender_document",
            "company_id",
            "tender_id",
            "corrigendum_document_id",
        ),
        Index(
            "ix_tender_requirement_changes_tender_review",
            "company_id",
            "tender_id",
            "review_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    tender_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    corrigendum_document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    change_type: Mapped[str] = mapped_column(String(20), nullable=False)
    lineage_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    baseline_requirement_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    baseline_change_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    correction_of_change_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    original_wording: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_source_document_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    original_source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amended_wording: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_wording: Mapped[str] = mapped_column(Text, nullable=False)
    source_page: Mapped[int] = mapped_column(Integer, nullable=False)
    change_key: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_wording: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
