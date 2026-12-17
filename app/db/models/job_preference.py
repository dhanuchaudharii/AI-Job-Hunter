import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import JSONType, TimestampMixin


class JobPreference(TimestampMixin, Base):
    """One saved, editable job search preference set owned by an API user."""

    __tablename__ = "job_preferences"
    __table_args__ = (
        CheckConstraint(
            "discovery_interval_minutes >= 60 AND discovery_interval_minutes <= 10080",
            name="ck_job_preferences_interval_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    target_roles: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    custom_job_titles: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    job_types: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    experience_levels: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    locations: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    work_modes: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    enabled_sources: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    discovery_interval_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=720, server_default="720"
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
