from typing import TypedDict


class TenderComplianceState(TypedDict):
    workflow_id: str
    company_id: str
    tender_id: str
    company_document_ids: list[str]
    corrigendum_document_ids: list[str]
    corrigendum_index: int
    evidence_index: int
    retry_count: int
    completed_stages: list[str]
    assessment_id: str | None
