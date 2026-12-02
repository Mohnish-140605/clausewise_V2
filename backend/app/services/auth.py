import hashlib
import hmac
import json
import logging
import secrets
import smtplib
import time
from email.message import EmailMessage
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request as UrlRequest, urlopen
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.errors import ApplicationError
from app.models.auth import AuthChallenge, AuthSession, CompanyMembership, User
from app.models.company import Company
from app.schemas.auth import CompanyMemberAdd, CompanyMemberRead, CompanyMembershipRead

logger = logging.getLogger("clausewise.auth")
MAX_OTP_ATTEMPTS = 5


def _ensure_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _derive_display_name(email: str) -> str:
    local_part = email.split("@", 1)[0]
    cleaned = local_part.replace(".", " ").replace("_", " ").replace("-", " ").strip()
    return cleaned.title() if cleaned else "Workspace User"


class AuthService:
    """Manages passwordless OTP verification, bearer sessions, and company memberships."""

    def __init__(self, session: Session, app_settings: Settings = settings) -> None:
        self.session = session
        self.app_settings = app_settings

    def _hash_secret(self, raw_value: str) -> str:
        return hmac.new(
            self.app_settings.auth_secret_key.encode("utf-8"),
            raw_value.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def request_otp(self, email: str) -> tuple[AuthChallenge, str]:
        now = datetime.now(UTC)
        recent = list(self.session.scalars(
            select(AuthChallenge).where(
                AuthChallenge.email == email,
                AuthChallenge.created_at >= now - timedelta(hours=1),
            ).order_by(AuthChallenge.created_at.desc())
        ))
        active_challenge = next((challenge for challenge in recent if challenge.consumed_at is None), None)
        if active_challenge and (_ensure_utc(active_challenge.created_at) + timedelta(seconds=self.app_settings.auth_otp_resend_cooldown_seconds)) > now:
            raise ApplicationError(429, "otp_rate_limited", "Please wait", "Request another code after the short security cooldown.")
        if len(recent) >= self.app_settings.auth_otp_max_requests_per_hour:
            raise ApplicationError(429, "otp_rate_limited", "Too many codes", "Too many sign-in codes were requested. Try again later.")
        raw_code = f"{secrets.randbelow(1_000_000):06d}"
        challenge = AuthChallenge(
            email=email,
            code_hash=self._hash_secret(f"{email}:{raw_code}"),
            expires_at=now + timedelta(minutes=self.app_settings.auth_otp_ttl_minutes),
        )
        self.session.add(challenge)
        self.session.flush()
        logger.info("auth_otp_requested", extra={"email_hash": hashlib.sha256(email.encode()).hexdigest()[:16]})
        return challenge, raw_code

    def deliver_otp(self, email: str, code: str) -> None:
        if self.app_settings.auth_expose_dev_otp:
            return
        config = self.app_settings
        if not config.smtp_host or not config.smtp_from_email:
            raise ApplicationError(503, "email_delivery_unavailable", "Sign-in unavailable", "Email delivery is not configured. Contact your workspace administrator.")
        message = EmailMessage()
        message["Subject"] = "Your ClauseWise sign-in code"
        message["From"] = config.smtp_from_email
        message["To"] = email
        message.set_content(f"Your ClauseWise sign-in code is {code}. It expires in {config.auth_otp_ttl_minutes} minutes. If you did not request it, ignore this email.")
        try:
            with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=10) as smtp:
                if config.smtp_use_starttls:
                    smtp.starttls()
                if config.smtp_username:
                    smtp.login(config.smtp_username, config.smtp_password or "")
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            logger.exception("auth_otp_delivery_failed")
            raise ApplicationError(503, "email_delivery_failed", "Sign-in unavailable", "The sign-in code could not be sent. Please try again shortly.") from exc

    def verify_otp(
        self,
        email: str,
        code: str,
        full_name: str | None = None,
    ) -> tuple[str, AuthSession, User, list[CompanyMembershipRead]]:
        challenge = self.session.scalar(
            select(AuthChallenge)
            .where(
                AuthChallenge.email == email,
                AuthChallenge.consumed_at.is_(None),
            )
            .order_by(AuthChallenge.created_at.desc())
        )
        now = datetime.now(UTC)
        if challenge is None:
            raise ApplicationError(
                401,
                "otp_invalid",
                "Authentication failed",
                "No active verification code was found for this email. Request a new code.",
            )
        if _ensure_utc(challenge.expires_at) < now:
            raise ApplicationError(
                401,
                "otp_expired",
                "Verification code expired",
                "This verification code has expired. Request a new code.",
            )
        if challenge.attempts >= MAX_OTP_ATTEMPTS:
            raise ApplicationError(
                429,
                "otp_attempts_exceeded",
                "Too many attempts",
                "Too many incorrect verification attempts. Request a new code.",
            )

        expected_hash = self._hash_secret(f"{email}:{code}")
        if not hmac.compare_digest(challenge.code_hash, expected_hash):
            challenge.attempts += 1
            self.session.flush()
            raise ApplicationError(
                401,
                "otp_invalid",
                "Authentication failed",
                "The verification code is incorrect.",
            )

        challenge.consumed_at = now
        user = self.get_or_create_user(email=email, full_name=full_name)
        raw_token, auth_session = self.create_session_for_user(user.id)
        memberships = self.list_memberships_for_user(user.id)
        return raw_token, auth_session, user, memberships

    def get_or_create_user(self, email: str, full_name: str | None = None) -> User:
        user = self.session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                email=email,
                full_name=full_name or _derive_display_name(email),
            )
            self.session.add(user)
            self.session.flush()
        elif full_name and user.full_name != full_name:
            user.full_name = full_name
            self.session.flush()
        return user

    def create_session_for_user(self, user_id: UUID) -> tuple[str, AuthSession]:
        now = datetime.now(UTC)
        raw_token = secrets.token_urlsafe(32)
        auth_session = AuthSession(
            user_id=user_id,
            token_hash=self._hash_secret(raw_token),
            expires_at=now + timedelta(hours=self.app_settings.auth_session_ttl_hours),
            created_at=now,
            last_seen_at=now,
        )
        self.session.add(auth_session)
        self.session.flush()
        return raw_token, auth_session

    def authenticate_token(self, raw_token: str) -> tuple[User, AuthSession]:
        token_hash = self._hash_secret(raw_token)
        auth_session = self.session.scalar(
            select(AuthSession).where(AuthSession.token_hash == token_hash)
        )
        now = datetime.now(UTC)
        if (
            auth_session is None
            or auth_session.revoked_at is not None
            or _ensure_utc(auth_session.expires_at) < now
        ):
            raise ApplicationError(
                401,
                "unauthorized",
                "Authentication required",
                "Your session is missing or has expired. Sign in to continue.",
            )
        user = self.session.get(User, auth_session.user_id)
        if user is None:
            raise ApplicationError(
                401,
                "unauthorized",
                "Authentication required",
                "User account could not be found.",
            )
        auth_session.last_seen_at = now
        self.session.flush()
        return user, auth_session

    def revoke_session(self, auth_session: AuthSession) -> None:
        auth_session.revoked_at = datetime.now(UTC)
        self.session.flush()

    def list_memberships_for_user(self, user_id: UUID) -> list[CompanyMembershipRead]:
        rows = self.session.execute(
            select(CompanyMembership, Company)
            .join(Company, Company.id == CompanyMembership.company_id)
            .where(CompanyMembership.user_id == user_id)
            .order_by(Company.name, Company.id)
        ).all()
        return [
            CompanyMembershipRead(
                id=membership.id,
                company_id=company.id,
                company_name=company.name,
                company_industry=company.industry,
                role=membership.role,
                created_at=membership.created_at,
            )
            for membership, company in rows
        ]

    def list_companies_for_user(self, user_id: UUID) -> list[Company]:
        return list(
            self.session.scalars(
                select(Company)
                .join(CompanyMembership, CompanyMembership.company_id == Company.id)
                .where(CompanyMembership.user_id == user_id)
                .order_by(Company.name, Company.id)
            )
        )

    def add_membership(self, user_id: UUID, company_id: UUID, role: str = "admin") -> CompanyMembership:
        membership = CompanyMembership(user_id=user_id, company_id=company_id, role=role)
        self.session.add(membership)
        self.session.flush()
        return membership

    def require_company_membership(self, company_id: UUID, user_id: UUID) -> CompanyMembership:
        company = self.session.get(Company, company_id)
        if company is None:
            raise ApplicationError(404, "company_not_found", "Not found", "Company not found.")
        membership = self.session.scalar(
            select(CompanyMembership).where(
                CompanyMembership.company_id == company_id,
                CompanyMembership.user_id == user_id,
            )
        )
        if membership is None:
            raise ApplicationError(
                403,
                "forbidden",
                "Access denied",
                "You do not have access to this company workspace.",
            )
        return membership

    def list_company_members(self, company_id: UUID) -> list[CompanyMemberRead]:
        rows = self.session.execute(
            select(CompanyMembership, User)
            .join(User, User.id == CompanyMembership.user_id)
            .where(CompanyMembership.company_id == company_id)
            .order_by(CompanyMembership.created_at)
        ).all()
        return [
            CompanyMemberRead(
                user_id=user.id,
                email=user.email,
                full_name=user.full_name,
                role=membership.role,
                created_at=membership.created_at,
            )
            for membership, user in rows
        ]

    def add_company_member(self, company_id: UUID, data: CompanyMemberAdd) -> CompanyMemberRead:
        user = self.get_or_create_user(email=data.email, full_name=data.full_name)
        existing = self.session.scalar(
            select(CompanyMembership).where(
                CompanyMembership.company_id == company_id,
                CompanyMembership.user_id == user.id,
            )
        )
        if existing is not None:
            existing.role = data.role
            membership = existing
        else:
            membership = CompanyMembership(user_id=user.id, company_id=company_id, role=data.role)
            self.session.add(membership)
        self.session.flush()
        return CompanyMemberRead(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=membership.role,
            created_at=membership.created_at,
        )

    def user_count(self) -> int:
        return int(self.session.scalar(select(func.count()).select_from(User)) or 0)

    def is_google_configured(self) -> bool:
        return bool(
            self.app_settings.google_client_id
            and self.app_settings.google_client_id.strip()
            and self.app_settings.google_client_secret
            and self.app_settings.google_client_secret.strip()
        )

    def _sign_oauth_state(self) -> str:
        nonce = secrets.token_urlsafe(16)
        issued_at = str(int(time.time()))
        payload = f"{nonce}.{issued_at}"
        sig = self._hash_secret(f"google_state:{payload}")
        return f"{payload}.{sig}"

    def verify_oauth_state(self, state: str) -> None:
        parts = state.split(".")
        if len(parts) != 3:
            raise ApplicationError(
                400, "invalid_oauth_state", "OAuth error", "Invalid OAuth state parameter."
            )
        nonce, issued_at_str, sig = parts
        expected = self._hash_secret(f"google_state:{nonce}.{issued_at_str}")
        if not hmac.compare_digest(sig, expected):
            raise ApplicationError(
                400, "invalid_oauth_state", "OAuth error", "Invalid OAuth state signature."
            )
        try:
            issued_at = int(issued_at_str)
        except ValueError as exc:
            raise ApplicationError(
                400, "invalid_oauth_state", "OAuth error", "Malformed OAuth state timestamp."
            ) from exc
        if int(time.time()) - issued_at > 600:
            raise ApplicationError(
                400, "expired_oauth_state", "OAuth error", "OAuth sign-in request expired."
            )

    def build_google_authorize_url(self) -> str:
        if not self.is_google_configured():
            raise ApplicationError(
                503,
                "google_oauth_not_configured",
                "Google OAuth unavailable",
                "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in backend/.env to enable Google Sign-In.",
            )
        params = urlencode(
            {
                "client_id": self.app_settings.google_client_id,
                "redirect_uri": self.app_settings.google_redirect_uri,
                "response_type": "code",
                "scope": "openid email profile",
                "access_type": "online",
                "prompt": "select_account",
                "state": self._sign_oauth_state(),
            }
        )
        return f"https://accounts.google.com/o/oauth2/v2/auth?{params}"

    def complete_external_login(
        self,
        *,
        email: str,
        full_name: str | None = None,
    ) -> tuple[str, AuthSession, User, list[CompanyMembershipRead]]:
        normalized_email = email.strip().lower()
        user = self.get_or_create_user(email=normalized_email, full_name=full_name)
        raw_token, auth_session = self.create_session_for_user(user.id)
        memberships = self.list_memberships_for_user(user.id)
        return raw_token, auth_session, user, memberships

    def exchange_google_code(
        self,
        *,
        code: str,
        state: str,
    ) -> tuple[str, AuthSession, User, list[CompanyMembershipRead]]:
        if not self.is_google_configured():
            raise ApplicationError(
                503,
                "google_oauth_not_configured",
                "Google OAuth unavailable",
                "Google OAuth credentials are not configured.",
            )
        self.verify_oauth_state(state)
        body = urlencode(
            {
                "code": code,
                "client_id": self.app_settings.google_client_id,
                "client_secret": self.app_settings.google_client_secret,
                "redirect_uri": self.app_settings.google_redirect_uri,
                "grant_type": "authorization_code",
            }
        ).encode("utf-8")
        token_req = UrlRequest(
            "https://oauth2.googleapis.com/token",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urlopen(token_req, timeout=15) as resp:
                token_data = json.loads(resp.read().decode("utf-8"))
        except (HTTPError, URLError, json.JSONDecodeError) as exc:
            raise ApplicationError(
                401,
                "google_oauth_exchange_failed",
                "Google authentication failed",
                "Could not exchange authorization code with Google.",
            ) from exc

        google_access_token = token_data.get("access_token")
        if not google_access_token:
            raise ApplicationError(
                401,
                "google_oauth_exchange_failed",
                "Google authentication failed",
                "Google did not return an access token.",
            )

        userinfo_req = UrlRequest(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {google_access_token}"},
            method="GET",
        )
        try:
            with urlopen(userinfo_req, timeout=15) as resp:
                userinfo = json.loads(resp.read().decode("utf-8"))
        except (HTTPError, URLError, json.JSONDecodeError) as exc:
            raise ApplicationError(
                401,
                "google_userinfo_failed",
                "Google authentication failed",
                "Could not fetch verified profile from Google.",
            ) from exc

        email = userinfo.get("email")
        email_verified = userinfo.get("email_verified")
        if not email or not email_verified:
            raise ApplicationError(
                401,
                "google_email_unverified",
                "Google authentication failed",
                "Your Google account does not have a verified email address.",
            )
        full_name = userinfo.get("name")
        return self.complete_external_login(
            email=str(email),
            full_name=str(full_name).strip() if full_name else None,
        )

    def verify_google_id_token(
        self,
        credential: str,
    ) -> tuple[str, AuthSession, User, list[CompanyMembershipRead]]:
        if not self.app_settings.google_client_id:
            raise ApplicationError(
                503,
                "google_oauth_not_configured",
                "Google OAuth unavailable",
                "Google OAuth client ID is not configured.",
            )
        query = urlencode({"id_token": credential})
        req = UrlRequest(f"https://oauth2.googleapis.com/tokeninfo?{query}", method="GET")
        try:
            with urlopen(req, timeout=15) as resp:
                claims = json.loads(resp.read().decode("utf-8"))
        except (HTTPError, URLError, json.JSONDecodeError) as exc:
            raise ApplicationError(
                401,
                "google_token_invalid",
                "Google authentication failed",
                "Google ID token verification failed.",
            ) from exc

        if claims.get("aud") != self.app_settings.google_client_id:
            raise ApplicationError(
                401,
                "google_token_invalid",
                "Google authentication failed",
                "Google token audience mismatch.",
            )
        if str(claims.get("email_verified", "")).lower() != "true" or not claims.get("email"):
            raise ApplicationError(
                401,
                "google_email_unverified",
                "Google authentication failed",
                "Google account email is not verified.",
            )
        return self.complete_external_login(
            email=str(claims["email"]),
            full_name=str(claims["name"]).strip() if claims.get("name") else None,
        )
