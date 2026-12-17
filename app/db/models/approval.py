import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import EncryptedText

if TYPE_CHECKING:
    from app.db.models.application import Application
    from app.db.models.approval_audit import ApprovalAudit
    from app.db.models.email import EmailMessage


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(
            "(application_id IS NOT NULL) <> (email_id IS NOT NULL)",
            name="ck_approval_exactly_one_target",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'revoked')",
            name="ck_approval_status",
        ),
        CheckConstraint(
            "(action = 'application_submit' AND application_id IS NOT NULL) OR "
            "(action = 'email_send' AND email_id IS NOT NULL)",
            name="ck_approval_action_target",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("applications.id", ondelete="RESTRICT")
    )
    email_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("email_messages.id", ondelete="RESTRICT")
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", server_default="pending")
    requested_by: Mapped[str] = mapped_column(String(320), nullable=False, default="candidate")
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_approvals_requested_by_user_id_users"),
    )
    decided_by: Mapped[str | None] = mapped_column(String(320))
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_approvals_decided_by_user_id_users"),
    )
    decision_reason: Mapped[str | None] = mapped_column(EncryptedText())
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    application: Mapped["Application | None"] = relationship(back_populates="approvals")
    email: Mapped["EmailMessage | None"] = relationship(back_populates="approvals")
    audit_events: Mapped[list["ApprovalAudit"]] = relationship(back_populates="approval")
