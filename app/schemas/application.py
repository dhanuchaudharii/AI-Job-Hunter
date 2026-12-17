from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import ORMModel


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_profile_id: UUID
    job_id: UUID
    resume_version_id: UUID
    notes: str | None = None


class ApplicationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notes: str | None = Field(default=None, max_length=10000)


class ApplicationRead(ORMModel):
    id: UUID
    candidate_profile_id: UUID
    job_id: UUID
    resume_version_id: UUID
    status: str
    notes: str | None
    submitted_at: datetime | None
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime
