import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Uuid, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import EncryptedJSON, EncryptedText, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.resume_version import ResumeVersion


class ResumeAnalysis(TimestampMixin, Base):
    """Encrypted, evidence-preserving extraction for one immutable resume version."""

    __tablename__ = "resume_analyses"
    __table_args__ = (
        CheckConstraint("status IN ('complete', 'needs_review')", name="ck_resume_analysis_status"),
        UniqueConstraint("resume_version_id", name="uq_resume_analysis_resume_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resume_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resume_versions.id", ondelete="RESTRICT", name="fk_resume_analyses_resume_version_id_resume_versions"),
        nullable=False,
    )
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    extracted_text: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    structured_data: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON(), nullable=False)
    warnings: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON(), nullable=False, default=dict)
    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    resume_version: Mapped["ResumeVersion"] = relationship(back_populates="analysis")
