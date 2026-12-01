"""add provider-independent tender LLM interpretation

Revision ID: 4a2e8c1f6b73
Revises: c5a4ccd8be0d
Create Date: 2026-11-29
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4a2e8c1f6b73"
down_revision: Union[str, None] = "c5a4ccd8be0d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            DELETE FROM tender_requirements
            WHERE id IN (
                SELECT id
                FROM (
                    SELECT
                        id,
                        row_number() OVER (
                            PARTITION BY document_id, category, source_page, content_hash
                            ORDER BY created_at DESC, id DESC
                        ) AS duplicate_number
                    FROM tender_requirements
                ) ranked
                WHERE duplicate_number > 1
            )
            """
        )
    )
    with op.batch_alter_table("tender_requirements") as batch_op:
        batch_op.drop_constraint("uq_tender_requirements_run_source", type_="unique")
        batch_op.drop_constraint(
            "ck_tender_requirements_extraction_method",
            type_="check",
        )
        batch_op.create_unique_constraint(
            "uq_tender_requirements_document_source",
            ["document_id", "category", "source_page", "content_hash"],
        )
        batch_op.create_check_constraint(
            "ck_tender_requirements_extraction_method",
            "extraction_method IN ('rule_based', 'llm')",
        )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE tender_requirements SET extraction_method = 'rule_based' "
            "WHERE extraction_method = 'llm'"
        )
    )
    with op.batch_alter_table("tender_requirements") as batch_op:
        batch_op.drop_constraint(
            "uq_tender_requirements_document_source",
            type_="unique",
        )
        batch_op.drop_constraint(
            "ck_tender_requirements_extraction_method",
            type_="check",
        )
        batch_op.create_unique_constraint(
            "uq_tender_requirements_run_source",
            ["analysis_run_id", "category", "source_page", "content_hash"],
        )
        batch_op.create_check_constraint(
            "ck_tender_requirements_extraction_method",
            "extraction_method = 'rule_based'",
        )
