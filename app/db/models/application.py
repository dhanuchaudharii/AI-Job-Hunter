import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, Uuid, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import TimestampMixin

if TYPE_CHECKING:
    from app.db.models.activity import ActivityEvent
    from app.db.models.approval import Approval
    from app.db.models.candidate_profile import CandidateProfile
    from app.db.models.contact import RecruiterContact
    from app.db.models.email import EmailMessage
    from app.db.models.job import Job
    from app.db.models.recruiter_response import RecruiterResponse
    from app.db.models.resume_version import ResumeVersion


class Application(TimestampMixin, Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("candidate_profile_id", "job_id", name="uq_application_candidate_job"),
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'submitted', 'rejected', 'withdrawn')",
            name="ck_application_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("candidate_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False
    )
    resume_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("resume_versions.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft", server_default="draft")
    notes: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    candidate_profile: Mapped["CandidateProfile"] = relationship(back_populates="applications")
    job: Mapped["Job"] = relationship(back_populates="applications")
    resume_version: Mapped["ResumeVersion"] = relationship(back_populates="applications")
    events: Mapped[list["ActivityEvent"]] = relationship(back_populates="application")
    approvals: Mapped[list["Approval"]] = relationship(back_populates="application")
    contacts: Mapped[list["RecruiterContact"]] = relationship(back_populates="application")
    emails: Mapped[list["EmailMessage"]] = relationship(back_populates="application")
    responses: Mapped[list["RecruiterResponse"]] = relationship(back_populates="application")
