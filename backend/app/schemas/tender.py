from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.progress import ProcessingProgress

TenderTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]


class TenderCreate(BaseModel):
    title: TenderTitle
    tender_number: ShortText | None = None
    procuring_entity: ShortText | None = None
    description: str | None = Field(default=None, max_length=10_000)


class TenderUpdate(BaseModel):
    title: TenderTitle | None = None
    tender_number: ShortText | None = None
    procuring_entity: ShortText | None = None
    description: str | None = Field(default=None, max_length=10_000)


class TenderRead(BaseModel):
    id: UUID
    company_id: UUID
    title: str
    tender_number: str | None
    procuring_entity: str | None
    description: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TenderAnalysisRunRead(BaseModel):
    id: UUID
    status: str
    findings: list[dict[str, str]]
    page_count: int | None
    review_required: bool
    no_change_reviewed_at: datetime | None = None
    no_requirements_reviewed_at: datetime | None = None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class TenderDocumentRead(BaseModel):
    id: UUID
    company_id: UUID
    tender_id: UUID
    document_kind: str
    sequence_number: int
    original_filename: str
    sha256: str
    size_bytes: int
    content_type: str
    extraction_status: str
    extraction_error: str | None
    page_count: int | None
    current_job_id: UUID | None
    job_status: str | None = None
    progress: ProcessingProgress | None = None
    latest_analysis: TenderAnalysisRunRead | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TenderRequirementRead(BaseModel):
    id: UUID
    tender_id: UUID
    document_id: UUID
    analysis_run_id: UUID
    category: str
    original_wording: str
    reviewed_wording: str | None
    review_status: Literal["pending", "approved", "rejected"]
    reviewed_at: datetime | None
    source_document: str
    source_page: int
    extraction_method: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TenderRequirementEdit(BaseModel):
    reviewed_wording: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
    ]


class TenderRequirementReview(BaseModel):
    decision: Literal["approved", "rejected"]


class TenderNoRequirementsConfirmation(BaseModel):
    confirmed: Literal[True]


class TenderRequirementChangeRead(BaseModel):
    id: UUID
    tender_id: UUID
    corrigendum_document_id: UUID
    analysis_run_id: UUID
    category: str
    change_type: Literal["added", "modified", "removed"]
    lineage_id: UUID
    baseline_requirement_id: UUID | None
    baseline_change_id: UUID | None
    correction_of_change_id: UUID | None
    original_wording: str | None
    original_source_document: str | None
    original_source_page: int | None
    amended_wording: str | None
    reviewed_wording: str | None
    source_wording: str
    source_document: str
    source_page: int
    source_support_status: Literal["verified", "insufficient"]
    corrigendum_sequence: int
    review_status: Literal["pending", "approved", "rejected"]
    reviewed_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TenderRequirementChangeEdit(BaseModel):
    reviewed_wording: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
    ]


class TenderRequirementCorrectionCreate(BaseModel):
    category: Literal[
        "eligibility",
        "financial",
        "technical",
        "experience",
        "certificate",
        "supporting_document",
        "deadline",
    ]
    change_type: Literal["added", "modified"]
    wording: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
    ]
    source_wording: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
    ]
    source_page: int = Field(ge=1)


class TenderRequirementChangeReview(BaseModel):
    decision: Literal["approved", "rejected"]


class LatestTenderRequirementRead(BaseModel):
    version_id: UUID
    lineage_id: UUID
    category: str
    wording: str
    source_document: str
    source_page: int
    source_support_status: Literal["verified", "insufficient"]
    version_number: int
    last_change_type: Literal["added", "modified"] | None
