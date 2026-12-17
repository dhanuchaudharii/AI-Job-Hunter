import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import JSONType, TimestampMixin


class DiscoveryRun(TimestampMixin, Base):
    __tablename__ = "discovery_runs"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'partial', 'failed')", name="ck_discovery_run_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    initiated_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    sources_requested: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False, default=list)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    source_results: Mapped[list["DiscoverySourceResult"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="DiscoverySourceResult.started_at"
    )


class DiscoverySourceResult(TimestampMixin, Base):
    __tablename__ = "discovery_source_results"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'succeeded', 'partial', 'failed')", name="ck_discovery_source_result_status"
        ),
        CheckConstraint(
            "jobs_fetched >= 0 AND jobs_created >= 0 AND jobs_updated >= 0 AND jobs_skipped >= 0",
            name="ck_discovery_source_result_counts_nonnegative",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("discovery_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_key: Mapped[str] = mapped_column(String(40), nullable=False)
    target: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    jobs_fetched: Mapped[int] = mapped_column(nullable=False, default=0)
    jobs_created: Mapped[int] = mapped_column(nullable=False, default=0)
    jobs_updated: Mapped[int] = mapped_column(nullable=False, default=0)
    jobs_skipped: Mapped[int] = mapped_column(nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(300))
    error_retryable: Mapped[bool] = mapped_column(nullable=False, default=False, server_default="false")

    run: Mapped[DiscoveryRun] = relationship(back_populates="source_results")
