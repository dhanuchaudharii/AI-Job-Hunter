from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.schemas.common import ORMModel


class ContactCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID | None = None
    application_id: UUID | None = None
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=80)
    title: str | None = Field(default=None, max_length=200)
    company: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def require_job_or_application(self):
        if self.job_id is None and self.application_id is None:
            raise ValueError("A recruiter contact must be linked to a job or application")
        return self


class ContactUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=80)
    title: str | None = Field(default=None, max_length=200)
    company: str | None = Field(default=None, max_length=300)


class ContactRead(ORMModel):
    id: UUID
    job_id: UUID | None
    application_id: UUID | None
    full_name: str
    email: EmailStr
    phone: str | None
    title: str | None
    company: str | None
    created_at: datetime
    updated_at: datetime
