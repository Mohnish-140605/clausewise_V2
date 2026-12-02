from io import BytesIO
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_company_reviewer
from app.repositories.tenders import TenderRepository
from app.schemas.compliance import ComplianceAssessmentRead, ComplianceAssessmentSummary
from app.services.compliance import ComplianceAssessmentService
from app.services.compliance_export import build_compliance_pdf, build_compliance_xlsx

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


@router.get("/{assessment_id}/export")
def export_assessment(
    company_id: UUID,
    tender_id: UUID,
    assessment_id: UUID,
    format: Literal["pdf", "xlsx"] = Query(default="pdf"),
    session: Session = Depends(get_session),
) -> StreamingResponse:
    assessment = ComplianceAssessmentService(session, company_id, tender_id).get(assessment_id)
    tender = TenderRepository(session, company_id).get_tender(tender_id)
    tender_title = tender.title if tender is not None else None
    if format == "xlsx":
        payload = build_compliance_xlsx(assessment, tender_title=tender_title)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"compliance-report-{assessment_id}.xlsx"
    else:
        payload = build_compliance_pdf(assessment, tender_title=tender_title)
        media_type = "application/pdf"
        filename = f"compliance-report-{assessment_id}.pdf"
    return StreamingResponse(
        BytesIO(payload),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )
