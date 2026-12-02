from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.progress import ProcessingProgress

EvidenceReviewStatus = Literal["pending", "approved", "rejected"]


class CompanyEvidenceRunRead(BaseModel):
    id: UUID
    status: Literal["processing", "completed", "needs_ocr", "failed"]
    evidence_count: int
    page_count: int | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class CompanyDocumentRead(BaseModel):
    id: UUID
    company_id: UUID
    original_filename: str
    sha256: str
    size_bytes: int
    content_type: str
    extraction_status: Literal["pending", "processing", "completed", "needs_ocr", "failed"]
    extraction_error: str | None
    page_count: int | None
    current_job_id: UUID | None
    job_status: str | None = None
    progress: ProcessingProgress | None = None
    latest_run: CompanyEvidenceRunRead | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CompanyEvidenceRead(BaseModel):
    id: UUID
    company_id: UUID
    document_id: UUID
    run_id: UUID
    category: Literal[
        "eligibility",
        "financial",
        "experience",
        "technical",
        "certificate",
        "supporting_document",
        "business_information",
    ]
    extracted_value: str
    financial_year: str | None
    validity_period: str | None
    source_wording: str
    source_page: int
    extraction_status: Literal["explicit", "uncertain"]
    reviewed_value: str | None
    review_status: EvidenceReviewStatus
    reviewed_at: datetime | None
    source_document: str
    effective_value: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CompanyEvidenceEdit(BaseModel):
    reviewed_value: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
    ]


class CompanyEvidenceReview(BaseModel):
    decision: Literal["approved", "rejected"]


class CompanyEvidenceReviewSummary(BaseModel):
    pending: int = Field(ge=0)
    approved: int = Field(ge=0)
    rejected: int = Field(ge=0)
