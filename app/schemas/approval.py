from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import ORMModel


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, max_length=4000)


class ApprovalRevocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=4000)


class ApprovalAuditRead(ORMModel):
    id: UUID
    approval_id: UUID
    event: str
    actor: str
    from_status: str | None
    to_status: str
    reason: str | None
    occurred_at: datetime


class ApprovalRead(ORMModel):
    id: UUID
    application_id: UUID | None
    email_id: UUID | None
    action: str
    status: str
    requested_by: str
    decided_by: str | None
    decision_reason: str | None
    requested_at: datetime
    decided_at: datetime | None
    audit_events: list[ApprovalAuditRead] = Field(default_factory=list)
