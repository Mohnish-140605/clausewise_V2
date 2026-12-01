"""align company evidence categories with tender requirement categories

Revision ID: 81d2f3a6c905
Revises: 6c31a4e8d2f7
Create Date: 2026-11-30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "81d2f3a6c905"
down_revision: Union[str, None] = "6c31a4e8d2f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("company_evidence") as batch_op:
        batch_op.drop_constraint("ck_company_evidence_category", type_="check")
        batch_op.create_check_constraint(
            "ck_company_evidence_category",
            "category IN ('eligibility', 'financial', 'experience', 'technical', "
            "'certificate', 'supporting_document', 'business_information')",
        )


def downgrade() -> None:
    connection = op.get_bind()
    incompatible_category = connection.execute(
        sa.text(
            "SELECT id FROM company_evidence "
            "WHERE category IN ('eligibility', 'certificate', 'supporting_document') LIMIT 1"
        )
    ).first()
    if incompatible_category is not None:
        raise RuntimeError(
            "Cannot downgrade while company evidence uses categories unavailable "
            "in the previous schema."
        )

    with op.batch_alter_table("company_evidence") as batch_op:
        batch_op.drop_constraint("ck_company_evidence_category", type_="check")
        batch_op.create_check_constraint(
            "ck_company_evidence_category",
            "category IN ('financial', 'experience', 'technical', 'certification', "
            "'business_information')",
        )
