"""Rebuild assessment headers without cascading into detail snapshots."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6a3d8f1b9c42"
down_revision: Union[str, None] = "4b8c2f61a930"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        return

    with op.get_context().autocommit_block():
        op.execute("PRAGMA foreign_keys=OFF")
    try:
        with op.batch_alter_table(
            "compliance_assessments",
            recreate="always",
        ) as batch_op:
            batch_op.alter_column(
                "workflow_run_id",
                existing_type=sa.Uuid(),
                existing_nullable=True,
                nullable=True,
            )
    finally:
        with op.get_context().autocommit_block():
            op.execute("PRAGMA foreign_keys=ON")

    violations = bind.exec_driver_sql("PRAGMA foreign_key_check").all()
    if violations:
        raise RuntimeError(
            "The compliance assessment migration introduced foreign key violations."
        )


def downgrade() -> None:
    pass
