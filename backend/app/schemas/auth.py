import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MembershipRole = Literal["admin", "reviewer", "viewer"]


def _validate_email(value: str) -> str:
    cleaned = value.strip().lower()
    if not cleaned or len(cleaned) > 320 or not EMAIL_PATTERN.fullmatch(cleaned):
        raise ValueError("Enter a valid work email address.")
    return cleaned


class OtpRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    full_name: str | None = Field(default=None, max_length=200)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _validate_email(value)

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class OtpRequestResponse(BaseModel):
    email: str
    expires_in_minutes: int
    delivery: str
    dev_otp_code: str | None = None


class GoogleAuthConfigResponse(BaseModel):
    enabled: bool
    client_id: str | None = None
    login_url: str


class GoogleIdTokenRequest(BaseModel):
    credential: str = Field(min_length=10)


class OtpVerifyRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    code: str = Field(min_length=6, max_length=6)
    full_name: str | None = Field(default=None, max_length=200)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _validate_email(value)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.isdigit() or len(cleaned) != 6:
            raise ValueError("Verification code must be 6 digits.")
        return cleaned

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    created_at: datetime


class CompanyMembershipRead(BaseModel):
    id: UUID
    company_id: UUID
    company_name: str
    company_industry: str | None = None
    role: str
    created_at: datetime


class AuthSessionResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    user: UserRead
    memberships: list[CompanyMembershipRead]


class AuthMeResponse(BaseModel):
    user: UserRead
    memberships: list[CompanyMembershipRead]


class CompanyMemberRead(BaseModel):
    user_id: UUID
    email: str
    full_name: str
    role: str
    created_at: datetime


class CompanyMemberAdd(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    full_name: str | None = Field(default=None, max_length=200)
    role: MembershipRole = "reviewer"

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _validate_email(value)

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None
