from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

CompanyName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class CompanyCreate(BaseModel):
    name: CompanyName
    industry: str | None = Field(default=None, max_length=120)
    registration_number: str | None = Field(default=None, max_length=120)
    website: HttpUrl | None = None


class CompanyUpdate(BaseModel):
    name: CompanyName
    industry: str | None = Field(default=None, max_length=120)
    registration_number: str | None = Field(default=None, max_length=120)
    website: HttpUrl | None = None


class CompanyRead(BaseModel):
    id: UUID
    name: str
    industry: str | None
    registration_number: str | None
    website: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
