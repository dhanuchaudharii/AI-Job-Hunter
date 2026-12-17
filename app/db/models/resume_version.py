import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Uuid, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import EncryptedText

if TYPE_CHECKING:
    from app.db.models.application import Application
    from app.db.models.job import Job
    from app.db.models.job_match import JobMatch
    from app.db.models.resume import Resume
    from app.db.models.resume_analysis import ResumeAnalysis


class ResumeVersion(Base):
    __tablename__ = "resume_versions"
    __table_args__ = (
        CheckConstraint(
            "(version_type = 'original' AND job_id IS NULL AND parent_version_id IS NULL) OR "
            "(version_type = 'customized' AND job_id IS NOT NULL AND parent_version_id IS NOT NULL)",
            name="ck_resume_version_type_target",
        ),
        CheckConstraint("file_format IN ('pdf', 'docx')", name="ck_resume_version_format"),
        CheckConstraint("file_size_bytes > 0", name="ck_resume_version_positive_size"),
        UniqueConstraint("resume_id", "version_number", name="uq_resume_version_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resume_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("resumes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT")
    )
    parent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("resume_versions.id", ondelete="RESTRICT")
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    version_type: Mapped[Literal["original", "customized"]] = mapped_column(String(16), nullable=False)
    file_format: Mapped[Literal["pdf", "docx"]] = mapped_column(String(8), nullable=False)
    original_filename: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    resume: Mapped["Resume"] = relationship(back_populates="versions")
    job: Mapped["Job | None"] = relationship()
    parent_version: Mapped["ResumeVersion | None"] = relationship(
        remote_side="ResumeVersion.id", back_populates="derived_versions"
    )
    derived_versions: Mapped[list["ResumeVersion"]] = relationship(back_populates="parent_version")
    analysis: Mapped["ResumeAnalysis | None"] = relationship(back_populates="resume_version", uselist=False)
    applications: Mapped[list["Application"]] = relationship(back_populates="resume_version")
    matches: Mapped[list["JobMatch"]] = relationship(back_populates="resume_version")
