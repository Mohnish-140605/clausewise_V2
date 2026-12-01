"""add corrigendum documents and requirement change history

Revision ID: 2b6f4a91c3d8
Revises: 7d3e2a91bc64
Create Date: 2026-11-29
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "2b6f4a91c3d8"
down_revision: Union[str, None] = "7d3e2a91bc64"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("tender_documents") as batch_op:
        batch_op.drop_constraint("uq_tender_documents_kind", type_="unique")
        batch_op.add_column(
            sa.Column("sequence_number", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.create_check_constraint(
            "ck_tender_documents_sequence_nonnegative",
            "sequence_number >= 0",
        )
        batch_op.create_unique_constraint(
            "uq_tender_documents_tender_sequence",
            ["company_id", "tender_id", "sequence_number"],
        )
    op.create_index(
        "uq_tender_documents_original_per_tender",
        "tender_documents",
        ["company_id", "tender_id"],
        unique=True,
        sqlite_where=sa.text("document_kind = 'original'"),
        postgresql_where=sa.text("document_kind = 'original'"),
    )

    with op.batch_alter_table("tender_requirements") as batch_op:
        batch_op.create_unique_constraint(
            "uq_tender_requirements_company_id_id",
            ["company_id", "id"],
        )

    op.create_table(
        "tender_requirement_changes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("tender_id", sa.Uuid(), nullable=False),
        sa.Column("corrigendum_document_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("change_type", sa.String(length=20), nullable=False),
        sa.Column("lineage_id", sa.Uuid(), nullable=False),
        sa.Column("baseline_requirement_id", sa.Uuid(), nullable=True),
        sa.Column("baseline_change_id", sa.Uuid(), nullable=True),
        sa.Column("original_wording", sa.Text(), nullable=True),
        sa.Column("original_source_document_id", sa.Uuid(), nullable=True),
        sa.Column("original_source_page", sa.Integer(), nullable=True),
        sa.Column("amended_wording", sa.Text(), nullable=True),
        sa.Column("source_wording", sa.Text(), nullable=False),
        sa.Column("source_page", sa.Integer(), nullable=False),
        sa.Column("change_key", sa.String(length=64), nullable=False),
        sa.Column("reviewed_wording", sa.Text(), nullable=True),
        sa.Column(
            "review_status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "category IN ('eligibility', 'financial', 'technical', 'experience', "
            "'certificate', 'supporting_document', 'deadline')",
            name="ck_tender_requirement_changes_category",
        ),
        sa.CheckConstraint(
            "change_type IN ('added', 'modified', 'removed')",
            name="ck_tender_requirement_changes_type",
        ),
        sa.CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected')",
            name="ck_tender_requirement_changes_review_status",
        ),
        sa.CheckConstraint(
            "source_page > 0",
            name="ck_tender_requirement_changes_source_page_positive",
        ),
        sa.CheckConstraint(
            "original_source_page IS NULL OR original_source_page > 0",
            name="ck_tender_requirement_changes_original_page_positive",
        ),
        sa.CheckConstraint(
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
        sa.CheckConstraint(
            "(change_type = 'removed' AND amended_wording IS NULL) OR "
            "(change_type IN ('added', 'modified') AND amended_wording IS NOT NULL)",
            name="ck_tender_requirement_changes_amended_wording",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "tender_id"],
            ["tenders.company_id", "tenders.id"],
            ondelete="CASCADE",
            name="fk_tender_requirement_changes_company_tender",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "corrigendum_document_id"],
            ["tender_documents.company_id", "tender_documents.id"],
            ondelete="CASCADE",
            name="fk_tender_requirement_changes_company_document",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "analysis_run_id"],
            ["tender_analysis_runs.company_id", "tender_analysis_runs.id"],
            ondelete="CASCADE",
            name="fk_tender_requirement_changes_company_analysis_run",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "original_source_document_id"],
            ["tender_documents.company_id", "tender_documents.id"],
            ondelete="RESTRICT",
            name="fk_tender_requirement_changes_company_original_source",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "baseline_requirement_id"],
            ["tender_requirements.company_id", "tender_requirements.id"],
            ondelete="RESTRICT",
            name="fk_tender_requirement_changes_company_baseline_requirement",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "baseline_change_id"],
            ["tender_requirement_changes.company_id", "tender_requirement_changes.id"],
            ondelete="RESTRICT",
            name="fk_tender_requirement_changes_company_baseline_change",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id",
            "id",
            name="uq_tender_requirement_changes_company_id_id",
        ),
        sa.UniqueConstraint(
            "corrigendum_document_id",
            "change_key",
            name="uq_tender_requirement_changes_document_key",
        ),
    )
    op.create_index(
        "ix_tender_requirement_changes_lineage_id",
        "tender_requirement_changes",
        ["lineage_id"],
        unique=False,
    )
    op.create_index(
        "ix_tender_requirement_changes_tender_document",
        "tender_requirement_changes",
        ["company_id", "tender_id", "corrigendum_document_id"],
        unique=False,
    )
    op.create_index(
        "ix_tender_requirement_changes_tender_review",
        "tender_requirement_changes",
        ["company_id", "tender_id", "review_status"],
        unique=False,
    )


def downgrade() -> None:
    connection = op.get_bind()
    duplicate_corrigenda = connection.execute(
        sa.text(
            """
            SELECT tender_id
            FROM tender_documents
            WHERE document_kind = 'corrigendum'
            GROUP BY tender_id
            HAVING count(*) > 1
            LIMIT 1
            """
        )
    ).first()
    if duplicate_corrigenda is not None:
        raise RuntimeError(
            "Cannot downgrade while a tender has multiple corrigenda; "
            "the prior schema allows only one document of each kind."
        )

    op.drop_index(
        "ix_tender_requirement_changes_tender_review",
        table_name="tender_requirement_changes",
    )
    op.drop_index(
        "ix_tender_requirement_changes_tender_document",
        table_name="tender_requirement_changes",
    )
    op.drop_index(
        "ix_tender_requirement_changes_lineage_id",
        table_name="tender_requirement_changes",
    )
    op.drop_table("tender_requirement_changes")
    with op.batch_alter_table("tender_requirements") as batch_op:
        batch_op.drop_constraint(
            "uq_tender_requirements_company_id_id",
            type_="unique",
        )
    op.drop_index(
        "uq_tender_documents_original_per_tender",
        table_name="tender_documents",
    )
    with op.batch_alter_table("tender_documents") as batch_op:
        batch_op.drop_constraint(
            "uq_tender_documents_tender_sequence",
            type_="unique",
        )
        batch_op.drop_constraint(
            "ck_tender_documents_sequence_nonnegative",
            type_="check",
        )
        batch_op.drop_column("sequence_number")
        batch_op.create_unique_constraint(
            "uq_tender_documents_kind",
            ["tender_id", "document_kind"],
        )
