from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_company_reviewer
from app.schemas.compliance import ComplianceAssessmentRead, ComplianceAssessmentSummary
from app.services.compliance import ComplianceAssessmentService

router = APIRouter(
    prefix="/companies/{company_id}/tenders/{tender_id}/assessments",
    tags=["compliance assessments"],
)


@router.post("", response_model=ComplianceAssessmentRead, status_code=status.HTTP_201_CREATED)
def create_assessment(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> ComplianceAssessmentRead:
    return ComplianceAssessmentService(session, company_id, tender_id).create()


@router.get("", response_model=list[ComplianceAssessmentSummary])
def list_assessments(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
) -> list[ComplianceAssessmentSummary]:
    return ComplianceAssessmentService(
        session, company_id, tender_id
    ).list_assessments()


@router.get("/{assessment_id}", response_model=ComplianceAssessmentRead)
def get_assessment(
    company_id: UUID,
    tender_id: UUID,
    assessment_id: UUID,
    session: Session = Depends(get_session),
) -> ComplianceAssessmentRead:
    return ComplianceAssessmentService(session, company_id, tender_id).get(assessment_id)
