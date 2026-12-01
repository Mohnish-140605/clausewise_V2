"""add isolated company evidence documents and human review

Revision ID: 6c31a4e8d2f7
Revises: 2b6f4a91c3d8
Create Date: 2026-11-30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6c31a4e8d2f7"
down_revision: Union[str, None] = "2b6f4a91c3d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "company_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column(
            "extraction_status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("extraction_error", sa.Text(), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("current_job_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "extraction_status IN ('pending', 'processing', 'completed', 'needs_ocr', 'failed')",
            name="ck_company_documents_extraction_status",
        ),
        sa.CheckConstraint(
            "size_bytes > 0",
            name="ck_company_documents_size_positive",
        ),
        sa.CheckConstraint(
            "page_count IS NULL OR page_count >= 0",
            name="ck_company_documents_page_count_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            ondelete="CASCADE",
            name="fk_company_documents_company",
        ),
        sa.ForeignKeyConstraint(
            ["current_job_id"],
            ["jobs.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id",
            "id",
            name="uq_company_documents_company_id_id",
        ),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index(
        "ix_company_documents_company_id",
        "company_documents",
        ["company_id"],
        unique=False,
    )
    op.create_index(
        "ix_company_documents_current_job_id",
        "company_documents",
        ["current_job_id"],
        unique=False,
    )
    op.create_index(
        "ix_company_documents_company_created",
        "company_documents",
        ["company_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "company_evidence_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("evidence_count", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('processing', 'completed', 'needs_ocr', 'failed')",
            name="ck_company_evidence_runs_status",
        ),
        sa.CheckConstraint(
            "evidence_count >= 0",
            name="ck_company_evidence_runs_count_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_runs_company",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "document_id"],
            ["company_documents.company_id", "company_documents.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_runs_company_document",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_runs_job",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id",
            "id",
            name="uq_company_evidence_runs_company_id_id",
        ),
        sa.UniqueConstraint("job_id", name="uq_company_evidence_runs_job_id"),
    )
    op.create_index(
        "ix_company_evidence_runs_document_created",
        "company_evidence_runs",
        ["document_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "company_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("extracted_value", sa.Text(), nullable=False),
        sa.Column("financial_year", sa.String(length=100), nullable=True),
        sa.Column("validity_period", sa.String(length=500), nullable=True),
        sa.Column("source_wording", sa.Text(), nullable=False),
        sa.Column("source_page", sa.Integer(), nullable=False),
        sa.Column("extraction_status", sa.String(length=20), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("reviewed_value", sa.Text(), nullable=True),
        sa.Column(
            "review_status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "category IN ('eligibility', 'financial', 'experience', 'technical', "
            "'certificate', 'supporting_document', 'business_information')",
            name="ck_company_evidence_category",
        ),
        sa.CheckConstraint(
            "extraction_status IN ('explicit', 'uncertain')",
            name="ck_company_evidence_extraction_status",
        ),
        sa.CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected')",
            name="ck_company_evidence_review_status",
        ),
        sa.CheckConstraint(
            "source_page > 0",
            name="ck_company_evidence_source_page_positive",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "document_id"],
            ["company_documents.company_id", "company_documents.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_company_document",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "run_id"],
            ["company_evidence_runs.company_id", "company_evidence_runs.id"],
            ondelete="CASCADE",
            name="fk_company_evidence_company_run",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id",
            "id",
            name="uq_company_evidence_company_id_id",
        ),
        sa.UniqueConstraint(
            "document_id",
            "content_hash",
            name="uq_company_evidence_document_content",
        ),
    )
    op.create_index(
        "ix_company_evidence_company_review",
        "company_evidence",
        ["company_id", "review_status", "category"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_company_evidence_company_review", table_name="company_evidence")
    op.drop_table("company_evidence")
    op.drop_index(
        "ix_company_evidence_runs_document_created",
        table_name="company_evidence_runs",
    )
    op.drop_table("company_evidence_runs")
    op.drop_index(
        "ix_company_documents_company_created",
        table_name="company_documents",
    )
    op.drop_index("ix_company_documents_current_job_id", table_name="company_documents")
    op.drop_index("ix_company_documents_company_id", table_name="company_documents")
    op.drop_table("company_documents")
