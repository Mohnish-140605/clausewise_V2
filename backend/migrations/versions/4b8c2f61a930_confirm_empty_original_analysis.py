"""track human confirmation of empty original tender analysis

Revision ID: 4b8c2f61a930
Revises: 3a7c91e4b2d8
Create Date: 2026-12-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4b8c2f61a930"
down_revision: Union[str, None] = "3a7c91e4b2d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "tender_analysis_runs",
        sa.Column("no_requirements_reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("tender_analysis_runs", "no_requirements_reviewed_at")
