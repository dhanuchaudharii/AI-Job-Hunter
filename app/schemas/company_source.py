from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import Page

CompanySourceStatus = Literal[
    "automated",
    "manual",
    "pending_authorization",
    "unsupported",
    "disabled",
    "verification_required",
]
CompanySourceSetupStatus = Literal[
    "manual",
    "pending_authorization",
    "unsupported",
    "verification_required",
]


def _clean_required(value: str, label: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError(f"{label} cannot be blank")
    return value


class CompanySourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(min_length=1, max_length=300)
    official_career_website_url: AnyHttpUrl
    source_key: str = Field(min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    source_name: str = Field(min_length=1, max_length=120)
    ats_provider: str | None = Field(default=None, max_length=80)
    integration_method: str = Field(default="unknown", min_length=1, max_length=80)
    status: CompanySourceSetupStatus = "verification_required"

    @field_validator("company_name", "source_name", "integration_method")
    @classmethod
    def clean_required_text(cls, value: str, info) -> str:
        return _clean_required(value, info.field_name.replace("_", " ").title())

    @field_validator("source_key")
    @classmethod
    def normalize_source_key(cls, value: str) -> str:
        return _clean_required(value, "Source key").casefold()

    @field_validator("ats_provider")
    @classmethod
    def clean_provider(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_required(value, "ATS provider")


class CompanySourceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str | None = Field(default=None, min_length=1, max_length=300)
    official_career_website_url: AnyHttpUrl | None = None
    source_key: str | None = Field(
        default=None, min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$"
    )
    source_name: str | None = Field(default=None, min_length=1, max_length=120)
    ats_provider: str | None = Field(default=None, max_length=80)
    integration_method: str | None = Field(default=None, min_length=1, max_length=80)
    status: CompanySourceSetupStatus | None = None

    @field_validator("company_name", "source_name", "integration_method")
    @classmethod
    def clean_optional_required_text(cls, value: str | None, info) -> str | None:
        if value is None:
            return None
        return _clean_required(value, info.field_name.replace("_", " ").title())

    @field_validator("source_key")
    @classmethod
    def normalize_optional_source_key(cls, value: str | None) -> str | None:
        return None if value is None else _clean_required(value, "Source key").casefold()

    @field_validator("ats_provider")
    @classmethod
    def clean_optional_provider(cls, value: str | None) -> str | None:
        return None if value is None else _clean_required(value, "ATS provider")


class CompanySourceVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_source_url: AnyHttpUrl
    verified_public_identifier: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    )

    @field_validator("verified_public_identifier")
    @classmethod
    def clean_identifier(cls, value: str | None) -> str | None:
        return None if value is None else _clean_required(value, "Public identifier")


class CompanySourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_name: str
    official_career_website_url: str
    source_key: str
    source_name: str
    ats_provider: str | None
    integration_method: str
    verified_public_identifier: str | None
    verification_status: str
    verification_source_url: str | None
    verified_at: datetime | None
    automation_available: bool
    status: CompanySourceStatus
    is_active: bool
    last_successful_fetch: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class CompanySourcePage(Page[CompanySourceRead]):
    pass
