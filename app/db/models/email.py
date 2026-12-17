import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import EncryptedText, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.application import Application
    from app.db.models.approval import Approval
    from app.db.models.contact import RecruiterContact
    from app.db.models.recruiter_response import RecruiterResponse


class EmailMessage(TimestampMixin, Base):
    __tablename__ = "email_messages"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'sent', 'cancelled')",
            name="ck_email_message_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recruiter_contacts.id", ondelete="RESTRICT")
    )
    recipient_email: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    subject: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    body: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft", server_default="draft")
    gmail_message_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    application: Mapped["Application"] = relationship(back_populates="emails")
    contact: Mapped["RecruiterContact | None"] = relationship()
    approvals: Mapped[list["Approval"]] = relationship(back_populates="email")
    responses: Mapped[list["RecruiterResponse"]] = relationship(back_populates="email")
