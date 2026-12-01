from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CompanyDocument(Base):
    __tablename__ = "company_documents"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_company_documents_company_id_id"),
        CheckConstraint(
            "extraction_status IN ('pending', 'processing', 'completed', 'needs_ocr', 'failed')",
            name="ck_company_documents_extraction_status",
        ),
        CheckConstraint("size_bytes > 0", name="ck_company_documents_size_positive"),
        CheckConstraint(
            "page_count IS NULL OR page_count >= 0",
            name="ck_company_documents_page_count_nonnegative",
        ),
        ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            ondelete="CASCADE",
            name="fk_company_documents_company",
        ),
        Index("ix_company_documents_company_created", "company_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    extraction_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    extraction_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_job_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class CompanyEvidenceRun(Base):
    __tablename__ = "company_evidence_runs"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_company_evidence_runs_job_id"),
        UniqueConstraint("company_id", "id", name="uq_company_evidence_runs_company_id_id"),
        CheckConstraint(
            "status IN ('processing', 'completed', 'needs_ocr', 'failed')",
            name="ck_company_evidence_runs_status",
        ),
        CheckConstraint("evidence_count >= 0", name="ck_company_evidence_runs_count_nonnegative"),
        ForeignKeyConstraint(
            ["company_id", "document_id"],
            ["company_documents.company_id", "company_documents.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_runs_company_document",
        ),
        ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_runs_company",
        ),
        ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_runs_job",
        ),
        Index("ix_company_evidence_runs_document_created", "document_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="processing")
    evidence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CompanyEvidence(Base):
    __tablename__ = "company_evidence"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_company_evidence_company_id_id"),
        UniqueConstraint(
            "document_id",
            "content_hash",
            name="uq_company_evidence_document_content",
        ),
        CheckConstraint(
            "category IN ('eligibility', 'financial', 'experience', 'technical', "
            "'certificate', 'supporting_document', 'business_information')",
            name="ck_company_evidence_category",
        ),
        CheckConstraint(
            "extraction_status IN ('explicit', 'uncertain')",
            name="ck_company_evidence_extraction_status",
        ),
        CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected')",
            name="ck_company_evidence_review_status",
        ),
        CheckConstraint("source_page > 0", name="ck_company_evidence_source_page_positive"),
        ForeignKeyConstraint(
            ["company_id", "document_id"],
            ["company_documents.company_id", "company_documents.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_company_document",
        ),
        ForeignKeyConstraint(
            ["company_id", "run_id"],
            ["company_evidence_runs.company_id", "company_evidence_runs.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_company_run",
        ),
        Index(
            "ix_company_evidence_company_review",
            "company_id",
            "review_status",
            "category",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    extracted_value: Mapped[str] = mapped_column(Text, nullable=False)
    financial_year: Mapped[str | None] = mapped_column(String(100), nullable=True)
    validity_period: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_wording: Mapped[str] = mapped_column(Text, nullable=False)
    source_page: Mapped[int] = mapped_column(Integer, nullable=False)
    extraction_status: Mapped[str] = mapped_column(String(20), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
