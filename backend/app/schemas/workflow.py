from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

WorkflowStatus = Literal[
    "queued",
    "running",
    "waiting_for_review",
    "waiting_for_job",
    "failed",
    "completed",
]


class WorkflowStart(BaseModel):
    idempotency_key: str = Field(min_length=1, max_length=128)
    company_document_ids: list[UUID] = Field(default_factory=list, max_length=100)


class WorkflowEventRead(BaseModel):
    id: UUID
    event_type: str
    stage: str | None
    details: dict[str, object]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkflowRunRead(BaseModel):
    id: UUID
    company_id: UUID
    tender_id: UUID
    status: WorkflowStatus
    current_stage: str
    waiting_for: str | None
    waiting_document_id: UUID | None
    completed_stages: list[str]
    retry_count: int
    assessment_id: UUID | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    events: list[WorkflowEventRead] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class CorrigendumNoChangeConfirmation(BaseModel):
    confirmed: Literal[True]
