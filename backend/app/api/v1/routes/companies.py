from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.schemas.company import CompanyCreate, CompanyRead
from app.services.company import CompanyService

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("", response_model=list[CompanyRead])
def list_companies(session: Session = Depends(get_session)) -> list[CompanyRead]:
    return CompanyService(session).list_companies()


@router.post("", response_model=CompanyRead, status_code=status.HTTP_201_CREATED)
def create_company(
    data: CompanyCreate,
    session: Session = Depends(get_session),
) -> CompanyRead:
    company = CompanyService(session).create_company(data)
    session.commit()
    session.refresh(company)
    return company


@router.get("/{company_id}", response_model=CompanyRead)
def get_company(
    company_id: UUID,
    session: Session = Depends(get_session),
) -> CompanyRead:
    return CompanyService(session).get_company(company_id)
