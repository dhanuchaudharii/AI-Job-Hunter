import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import EncryptedText

if TYPE_CHECKING:
    from app.db.models.application import Application
    from app.db.models.contact import RecruiterContact
    from app.db.models.email import EmailMessage


class RecruiterResponse(Base):
    __tablename__ = "recruiter_responses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recruiter_contacts.id", ondelete="RESTRICT"), nullable=False
    )
    email_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("email_messages.id", ondelete="RESTRICT")
    )
    message: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    response_type: Mapped[str] = mapped_column(String(32), nullable=False, default="reply")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    application: Mapped["Application"] = relationship(back_populates="responses")
    contact: Mapped["RecruiterContact"] = relationship(back_populates="responses")
    email: Mapped["EmailMessage | None"] = relationship(back_populates="responses")
