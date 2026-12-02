from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_app_settings, get_current_auth, get_session
from app.core.config import Settings
from app.core.errors import ApplicationError
from app.models.auth import AuthSession, User
from app.schemas.auth import (
    AuthMeResponse,
    AuthSessionResponse,
    GoogleAuthConfigResponse,
    GoogleIdTokenRequest,
    OtpRequest,
    OtpRequestResponse,
    OtpVerifyRequest,
    UserRead,
)
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/google/config", response_model=GoogleAuthConfigResponse)
def google_config(
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> GoogleAuthConfigResponse:
    service = AuthService(session, app_settings)
    enabled = service.is_google_configured()
    return GoogleAuthConfigResponse(
        enabled=enabled,
        client_id=app_settings.google_client_id if enabled else None,
        login_url=f"{app_settings.api_v1_prefix}/auth/google/login",
    )


@router.get("/google/login")
def google_login(
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> RedirectResponse:
    service = AuthService(session, app_settings)
    if not service.is_google_configured():
        target = f"{app_settings.frontend_app_url.rstrip('/')}/#auth_error=google_not_configured"
        return RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
    return RedirectResponse(url=service.build_google_authorize_url(), status_code=status.HTTP_302_FOUND)


@router.get("/google/callback")
def google_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> RedirectResponse:
    frontend_base = app_settings.frontend_app_url.rstrip("/")
    if error or not code or not state:
        reason = quote(error or "access_denied")
        return RedirectResponse(
            url=f"{frontend_base}/#auth_error={reason}",
            status_code=status.HTTP_302_FOUND,
        )
    service = AuthService(session, app_settings)
    try:
        raw_token, _, _, _ = service.exchange_google_code(code=code, state=state)
        session.commit()
    except ApplicationError as exc:
        session.rollback()
        return RedirectResponse(
            url=f"{frontend_base}/#auth_error={quote(exc.code)}",
            status_code=status.HTTP_302_FOUND,
        )
    return RedirectResponse(
        url=f"{frontend_base}/#auth_token={quote(raw_token)}",
        status_code=status.HTTP_302_FOUND,
    )


@router.post("/google/token", response_model=AuthSessionResponse)
def google_token_login(
    data: GoogleIdTokenRequest,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> AuthSessionResponse:
    service = AuthService(session, app_settings)
    raw_token, auth_session, user, memberships = service.verify_google_id_token(data.credential)
    session.commit()
    return AuthSessionResponse(
        access_token=raw_token,
        expires_at=auth_session.expires_at,
        user=UserRead.model_validate(user),
        memberships=memberships,
    )


@router.post("/request-otp", response_model=OtpRequestResponse)
def request_otp(
    data: OtpRequest,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> OtpRequestResponse:
    service = AuthService(session, app_settings)
    _, raw_code = service.request_otp(data.email)
    session.commit()
    return OtpRequestResponse(
        email=data.email,
        expires_in_minutes=app_settings.auth_otp_ttl_minutes,
        delivery="local_workspace" if app_settings.auth_expose_dev_otp else "email",
        dev_otp_code=raw_code if app_settings.auth_expose_dev_otp else None,
    )


@router.post("/verify-otp", response_model=AuthSessionResponse)
def verify_otp(
    data: OtpVerifyRequest,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> AuthSessionResponse:
    service = AuthService(session, app_settings)
    raw_token, auth_session, user, memberships = service.verify_otp(
        email=data.email,
        code=data.code,
        full_name=data.full_name,
    )
    session.commit()
    return AuthSessionResponse(
        access_token=raw_token,
        expires_at=auth_session.expires_at,
        user=UserRead.model_validate(user),
        memberships=memberships,
    )


@router.get("/me", response_model=AuthMeResponse)
def get_me(
    auth: tuple[User, AuthSession] = Depends(get_current_auth),
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> AuthMeResponse:
    user, _ = auth
    memberships = AuthService(session, app_settings).list_memberships_for_user(user.id)
    return AuthMeResponse(
        user=UserRead.model_validate(user),
        memberships=memberships,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    auth: tuple[User, AuthSession] = Depends(get_current_auth),
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_app_settings),
) -> None:
    _, auth_session = auth
    AuthService(session, app_settings).revoke_session(auth_session)
    session.commit()
