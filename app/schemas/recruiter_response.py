from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.common import ORMModel


class RecruiterResponseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact_id: UUID
    email_id: UUID | None = None
    message: str = Field(min_length=1, max_length=50000)
    response_type: str = Field(default="reply", min_length=1, max_length=32)
    received_at: datetime


class RecruiterResponseRead(ORMModel):
    id: UUID
    application_id: UUID
    contact_id: UUID
    email_id: UUID | None
    message: str
    response_type: str
    received_at: datetime
    created_at: datetime
