from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import ORMModel


class ResumeVersionRead(ORMModel):
    id: UUID
    job_id: UUID | None
    version_number: int
    version_type: Literal["original", "customized"]
    file_format: Literal["pdf", "docx"]
    original_filename: str
    file_size_bytes: int
    created_at: datetime


class ResumeRead(ORMModel):
    id: UUID
    candidate_profile_id: UUID
    label: str
    created_at: datetime
    updated_at: datetime
    versions: list[ResumeVersionRead] = Field(default_factory=list)


class ResumeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(default=None, min_length=1, max_length=160)


class ResumeVersionPage(BaseModel):
    items: list[ResumeVersionRead]
    total: int
    skip: int
    limit: int
