"""add persistent LangGraph workflow runs

Revision ID: 3a7c91e4b2d8
Revises: 91d6f2a4c7e1
Create Date: 2026-11-29 02:10:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "3a7c91e4b2d8"
down_revision: Union[str, None] = "91d6f2a4c7e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "tender_analysis_runs",
        sa.Column("no_change_reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("tender_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("active_key", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("current_stage", sa.String(length=80), nullable=False),
        sa.Column("waiting_for", sa.String(length=80), nullable=True),
        sa.Column("waiting_document_id", sa.Uuid(), nullable=True),
        sa.Column("waiting_job_id", sa.Uuid(), nullable=True),
        sa.Column("corrigendum_document_ids", sa.JSON(), nullable=False),
        sa.Column("selected_company_document_ids", sa.JSON(), nullable=False),
        sa.Column("completed_stages", sa.JSON(), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.String(length=2000), nullable=True),
        sa.Column("lock_token", sa.String(length=36), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'waiting_for_review', 'waiting_for_job', "
            "'failed', 'completed')",
            name="ck_workflow_runs_status",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "tender_id"],
            ["tenders.company_id", "tenders.id"],
            ondelete="CASCADE",
            name="fk_workflow_runs_company_tender",
        ),
        sa.ForeignKeyConstraint(
            ["waiting_job_id"],
            ["jobs.id"],
            ondelete="SET NULL",
            name="fk_workflow_runs_waiting_job",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id",
            "id",
            name="uq_workflow_runs_company_id_id",
        ),
        sa.UniqueConstraint(
            "company_id",
            "tender_id",
            "idempotency_key",
            name="uq_workflow_runs_idempotency",
        ),
        sa.UniqueConstraint(
            "company_id",
            "tender_id",
            "active_key",
            name="uq_workflow_runs_active",
        ),
        sa.UniqueConstraint("thread_id", name="uq_workflow_runs_thread"),
    )
    op.create_index(
        "ix_workflow_runs_company_tender_status",
        "workflow_runs",
        ["company_id", "tender_id", "status", "created_at"],
    )
    op.create_table(
        "workflow_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_run_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("stage", sa.String(length=80), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id", "workflow_run_id"],
            ["workflow_runs.company_id", "workflow_runs.id"],
            ondelete="CASCADE",
            name="fk_workflow_events_company_run",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_workflow_events_run_created",
        "workflow_events",
        ["company_id", "workflow_run_id", "created_at"],
    )
    _add_assessment_workflow_reference()


def _add_assessment_workflow_reference() -> None:
    with op.batch_alter_table(
        "compliance_assessments",
        recreate="always",
    ) as batch_op:
        batch_op.add_column(sa.Column("workflow_run_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            "fk_compliance_assessments_company_workflow",
            "workflow_runs",
            ["company_id", "workflow_run_id"],
            ["company_id", "id"],
            ondelete="RESTRICT",
        )
        batch_op.create_unique_constraint(
            "uq_compliance_assessments_workflow",
            ["company_id", "workflow_run_id"],
        )


def downgrade() -> None:
    _drop_assessment_workflow_reference()
    op.drop_index("ix_workflow_events_run_created", table_name="workflow_events")
    op.drop_table("workflow_events")
    op.drop_index("ix_workflow_runs_company_tender_status", table_name="workflow_runs")
    op.drop_table("workflow_runs")
    op.drop_column("tender_analysis_runs", "no_change_reviewed_at")


def _drop_assessment_workflow_reference() -> None:
    with op.batch_alter_table(
        "compliance_assessments",
        recreate="always",
    ) as batch_op:
        batch_op.drop_constraint(
            "uq_compliance_assessments_workflow",
            type_="unique",
        )
        batch_op.drop_constraint(
            "fk_compliance_assessments_company_workflow",
            type_="foreignkey",
        )
        batch_op.drop_column("workflow_run_id")
