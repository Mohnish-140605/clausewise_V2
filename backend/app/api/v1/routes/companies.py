from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_app_settings,
    get_current_user,
    get_session,
    require_company_admin,
    require_company_member,
)
from app.core.config import Settings
from app.models.auth import CompanyMembership, User
from app.schemas.auth import CompanyMemberAdd, CompanyMemberRead
from app.schemas.company import CompanyCreate, CompanyRead
from app.schemas.company import CompanyUpdate
from app.services.auth import AuthService
from app.services.company import CompanyService

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("", response_model=list[CompanyRead])
def list_companies(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> list[CompanyRead]:
    return AuthService(session, app_settings).list_companies_for_user(current_user.id)


@router.post("", response_model=CompanyRead, status_code=status.HTTP_201_CREATED)
def create_company(
    data: CompanyCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> CompanyRead:
    company = CompanyService(session).create_company(data)
    AuthService(session, app_settings).add_membership(
        user_id=current_user.id,
        company_id=company.id,
        role="admin",
    )
    session.commit()
    session.refresh(company)
    return company


@router.get("/{company_id}", response_model=CompanyRead)
def get_company(
    company_id: UUID,
    _membership: CompanyMembership = Depends(require_company_member),
    session: Session = Depends(get_session),
) -> CompanyRead:
    return CompanyService(session).get_company(company_id)


@router.patch("/{company_id}", response_model=CompanyRead)
def update_company(
    company_id: UUID,
    data: CompanyUpdate,
    _membership: CompanyMembership = Depends(require_company_admin),
    session: Session = Depends(get_session),
) -> CompanyRead:
    company = CompanyService(session).update_company(company_id, data)
    session.commit()
    session.refresh(company)
    return company


@router.patch("/{company_id}", response_model=CompanyRead)
def update_company(
    company_id: UUID,
    data: CompanyUpdate,
    _membership: CompanyMembership = Depends(require_company_admin),
    session: Session = Depends(get_session),
) -> CompanyRead:
    company = CompanyService(session).update_company(company_id, data)
    session.commit()
    session.refresh(company)
    return company


@router.get("/{company_id}/members", response_model=list[CompanyMemberRead])
def list_company_members(
    company_id: UUID,
    _membership: CompanyMembership = Depends(require_company_member),
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> list[CompanyMemberRead]:
    return AuthService(session, app_settings).list_company_members(company_id)


@router.post(
    "/{company_id}/members",
    response_model=CompanyMemberRead,
    status_code=status.HTTP_201_CREATED,
)
def add_company_member(
    company_id: UUID,
    data: CompanyMemberAdd,
    _membership: CompanyMembership = Depends(require_company_admin),
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> CompanyMemberRead:
    member = AuthService(session, app_settings).add_company_member(company_id, data)
    session.commit()
    return member
