from datetime import datetime
from uuid import UUID

from app.schemas.common import ORMModel


class ActivityRead(ORMModel):
    id: UUID
    application_id: UUID
    event_type: str
    details: str | None
    occurred_at: datetime
