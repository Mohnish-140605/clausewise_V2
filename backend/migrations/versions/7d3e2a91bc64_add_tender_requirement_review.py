"""add human review fields to tender requirements

Revision ID: 7d3e2a91bc64
Revises: 4a2e8c1f6b73
Create Date: 2026-11-29
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7d3e2a91bc64"
down_revision: Union[str, None] = "4a2e8c1f6b73"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("tender_requirements") as batch_op:
        batch_op.add_column(sa.Column("reviewed_wording", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "review_status",
                sa.String(length=20),
                server_default="pending",
                nullable=False,
            )
        )
        batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_check_constraint(
            "ck_tender_requirements_review_status",
            "review_status IN ('pending', 'approved', 'rejected')",
        )


def downgrade() -> None:
    with op.batch_alter_table("tender_requirements") as batch_op:
        batch_op.drop_constraint("ck_tender_requirements_review_status", type_="check")
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("review_status")
        batch_op.drop_column("reviewed_wording")
