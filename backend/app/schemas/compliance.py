from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

ComplianceOutcome = Literal[
    "compliant",
    "partially_compliant",
    "non_compliant",
    "insufficient_evidence",
    "requires_review",
]


class ComplianceEvidenceRead(BaseModel):
    evidence_id: UUID
    category: str
    value: str
    financial_year: str | None
    validity_period: str | None
    source_wording: str
    source_document: str
    source_page: int
    extraction_status: Literal["explicit", "uncertain"]


class ComplianceAssessmentItemRead(BaseModel):
    id: UUID
    ordinal: int
    requirement_version_id: UUID
    requirement_version_kind: Literal["requirement", "change"]
    requirement_lineage_id: UUID
    category: str
    requirement_wording: str
    requirement_source_document: str
    requirement_source_page: int
    requirement_source_wording: str
    source_support_status: Literal["verified", "insufficient"]
    outcome: ComplianceOutcome
    comparison: str
    explanation: str
    evidence_considered: list[ComplianceEvidenceRead]

    model_config = ConfigDict(from_attributes=True)


class ComplianceAssessmentSummary(BaseModel):
    id: UUID
    company_id: UUID
    tender_id: UUID
    outcome: ComplianceOutcome
    result_count: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ComplianceAssessmentRead(ComplianceAssessmentSummary):
    results: list[ComplianceAssessmentItemRead]
