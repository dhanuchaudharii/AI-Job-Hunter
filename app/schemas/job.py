from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field

from app.schemas.common import ORMModel


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=40)
    external_id: str | None = Field(default=None, max_length=200)
    canonical_url: AnyHttpUrl | None = None
    title: str = Field(min_length=1, max_length=300)
    company: str = Field(min_length=1, max_length=300)
    location: str | None = Field(default=None, max_length=300)
    description: str = Field(min_length=1)
    requirements: dict[str, Any] = Field(default_factory=dict)
    posted_at: datetime | None = None


class JobUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=300)
    company: str | None = Field(default=None, min_length=1, max_length=300)
    location: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, min_length=1)
    requirements: dict[str, Any] | None = None
    posted_at: datetime | None = None


class JobRead(ORMModel):
    id: UUID
    source: str
    external_id: str | None
    canonical_url: str | None
    title: str
    company: str
    location: str | None
    description: str
    requirements: dict[str, Any]
    posted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JobMatchRead(ORMModel):
    id: UUID
    user_id: UUID | None
    resume_version_id: UUID
    job_id: UUID
    score: float
    match_status: str
    score_breakdown: dict[str, Any]
    explanation: str
    created_at: datetime
    updated_at: datetime


class JobMatchWithJobRead(JobMatchRead):
    job: JobRead
