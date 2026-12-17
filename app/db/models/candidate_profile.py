import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, ForeignKey, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import EncryptedText, JSONType, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.application import Application
    from app.db.models.resume import Resume


class CandidateProfile(TimestampMixin, Base):
    __tablename__ = "candidate_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Nullable only to preserve legacy profiles whose owner cannot be inferred safely.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    full_name: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    email: Mapped[str] = mapped_column(EncryptedText(), nullable=False)
    phone: Mapped[str | None] = mapped_column(EncryptedText())
    location: Mapped[str | None] = mapped_column(EncryptedText())
    skills: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    target_roles: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    resumes: Mapped[list["Resume"]] = relationship(back_populates="candidate_profile")
    applications: Mapped[list["Application"]] = relationship(back_populates="candidate_profile")
