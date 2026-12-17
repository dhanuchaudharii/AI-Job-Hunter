from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import ORMModel, Page


class DiscoveryTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_key: str = Field(min_length=1, max_length=40)
    target: str = Field(min_length=1, max_length=128)
    company_name: str = Field(min_length=1, max_length=300)

    @field_validator("source_key", "target", "company_name")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value


class DiscoveryRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preference_id: UUID | None = None
    targets: list[DiscoveryTarget] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def reject_duplicate_targets(self):
        keys = [(target.source_key.casefold(), target.target.casefold()) for target in self.targets]
        if len(keys) != len(set(keys)):
            raise ValueError("A source target can only be included once per discovery run")
        return self


class NormalizedJob(BaseModel):
    """Canonical internal job representation; source payloads never reach APIs directly."""
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=40)
    external_id: str = Field(min_length=1, max_length=200)
    canonical_url: AnyHttpUrl | None = None
    title: str = Field(min_length=1, max_length=300)
    company: str = Field(min_length=1, max_length=300)
    location: str | None = Field(default=None, max_length=300)
    description: str = Field(min_length=1)
    requirements: dict[str, Any] = Field(default_factory=dict)
    posted_at: datetime | None = None
    source_updated_at: datetime | None = None

    @field_validator("external_id", "title", "company", "description")
    @classmethod
    def trim_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Job field cannot be blank")
        return value

    @field_validator("location")
    @classmethod
    def clean_location(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class DiscoverySourceResultRead(ORMModel):
    id: UUID
    run_id: UUID
    source_key: str
    target: str
    status: str
    started_at: datetime
    completed_at: datetime | None
    jobs_fetched: int
    jobs_created: int
    jobs_updated: int
    jobs_skipped: int
    error_code: str | None
    error_message: str | None
    error_retryable: bool


class DiscoveryRunRead(ORMModel):
    id: UUID
    initiated_by: UUID
    status: str
    sources_requested: list[dict[str, Any]]
    started_at: datetime
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    source_results: list[DiscoverySourceResultRead]


class DiscoveryRunPage(Page[DiscoveryRunRead]):
    pass
