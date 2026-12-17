from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.common import ORMModel


class EmailCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    contact_id: UUID | None = None
    recipient_email: EmailStr
    subject: str = Field(min_length=1, max_length=998)
    body: str = Field(min_length=1, max_length=50000)


class EmailUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient_email: EmailStr | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=998)
    body: str | None = Field(default=None, min_length=1, max_length=50000)


class EmailRead(ORMModel):
    id: UUID
    application_id: UUID
    contact_id: UUID | None
    recipient_email: EmailStr
    subject: str
    body: str
    status: str
    gmail_message_id: str | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime
