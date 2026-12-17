import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import EncryptedText, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.application import Application
    from app.db.models.job import Job
    from app.db.models.recruiter_response import RecruiterResponse


class RecruiterContact(TimestampMixin, Base):
    __tablename__ = "recruiter_contacts"
    __table_args__ = (CheckConstraint("job_id IS NOT NULL OR application_id IS NOT NULL", name="ck_recruiter_contact_has_parent"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Nullable only for pre-existing contacts whose owner cannot be established safely.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT")
    )
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("applications.id", ondelete="RESTRICT")
    )
    full_name: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    email: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    phone: Mapped[str | None] = mapped_column(EncryptedText())
    title: Mapped[str | None] = mapped_column(String(200))
    company: Mapped[str | None] = mapped_column(String(300))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    job: Mapped["Job | None"] = relationship(back_populates="contacts")
    application: Mapped["Application | None"] = relationship(back_populates="contacts")
    responses: Mapped[list["RecruiterResponse"]] = relationship(back_populates="contact")
