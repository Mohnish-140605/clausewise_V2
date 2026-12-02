from collections.abc import Generator
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.errors import ApplicationError
from app.models.auth import AuthSession, CompanyMembership, User
from app.services.auth import AuthService


def get_session(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    with session_factory() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise


def get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "app_settings", settings)


def _extract_bearer_token(request: Request) -> str:
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise ApplicationError(
            401,
            "unauthorized",
            "Authentication required",
            "Sign in with your work email to access this workspace.",
        )
    return token.strip()


def get_current_auth(
    request: Request,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> tuple[User, AuthSession]:
    token = _extract_bearer_token(request)
    user, auth_session = AuthService(session, app_settings).authenticate_token(token)
    session.commit()
    return user, auth_session


def get_current_user(auth: tuple[User, AuthSession] = Depends(get_current_auth)) -> User:
    return auth[0]


def require_company_member(
    company_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> CompanyMembership:
    return AuthService(session, app_settings).require_company_membership(company_id, user.id)


def require_company_reviewer(
    membership: CompanyMembership = Depends(require_company_member),
) -> CompanyMembership:
    if membership.role not in {"admin", "reviewer"}:
        raise ApplicationError(
            403,
            "forbidden",
            "Insufficient permissions",
            "Reviewer or Admin access is required for this action.",
        )
    return membership


def require_company_admin(
    membership: CompanyMembership = Depends(require_company_member),
) -> CompanyMembership:
    if membership.role != "admin":
        raise ApplicationError(
            403,
            "forbidden",
            "Insufficient permissions",
            "Admin access is required to manage company members.",
        )
    return membership
