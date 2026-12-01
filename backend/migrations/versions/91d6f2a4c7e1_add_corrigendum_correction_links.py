"""add append-only corrigendum correction links

Revision ID: 91d6f2a4c7e1
Revises: 2c01acbd983f
Create Date: 2026-12-01 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "91d6f2a4c7e1"
down_revision: Union[str, None] = "2c01acbd983f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.get_context().autocommit_block():
            op.execute("PRAGMA foreign_keys=OFF")
        try:
            _add_correction_link()
        finally:
            with op.get_context().autocommit_block():
                op.execute("PRAGMA foreign_keys=ON")
        violations = bind.exec_driver_sql("PRAGMA foreign_key_check").all()
        if violations:
            raise RuntimeError("The corrigendum correction migration introduced FK violations.")
    else:
        _add_correction_link()


def _add_correction_link() -> None:
    with op.batch_alter_table("tender_requirement_changes") as batch_op:
        batch_op.add_column(
            sa.Column("correction_of_change_id", sa.Uuid(), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_tender_requirement_changes_company_correction_parent",
            "tender_requirement_changes",
            ["company_id", "correction_of_change_id"],
            ["company_id", "id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.get_context().autocommit_block():
            op.execute("PRAGMA foreign_keys=OFF")
        try:
            _drop_correction_link()
        finally:
            with op.get_context().autocommit_block():
                op.execute("PRAGMA foreign_keys=ON")
        violations = bind.exec_driver_sql("PRAGMA foreign_key_check").all()
        if violations:
            raise RuntimeError("The corrigendum correction downgrade introduced FK violations.")
    else:
        _drop_correction_link()


def _drop_correction_link() -> None:
    with op.batch_alter_table("tender_requirement_changes") as batch_op:
        batch_op.drop_constraint(
            "fk_tender_requirement_changes_company_correction_parent",
            type_="foreignkey",
        )
        batch_op.drop_column("correction_of_change_id")
