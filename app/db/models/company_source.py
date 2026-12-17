import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import TimestampMixin


class CompanySource(TimestampMixin, Base):
    """Verified or candidate company career source in the shared source registry."""

    __tablename__ = "company_sources"
    __table_args__ = (
        CheckConstraint(
            "length(trim(company_name)) > 0 "
            "AND length(trim(official_career_website_url)) > 0 "
            "AND length(trim(source_key)) > 0 "
            "AND length(trim(source_name)) > 0 "
            "AND length(trim(integration_method)) > 0",
            name="ck_company_sources_required_text",
        ),
        CheckConstraint("source_key = lower(source_key)", name="ck_company_sources_source_key_normalized"),
        CheckConstraint(
            "status IN ('automated', 'manual', 'pending_authorization', 'unsupported', "
            "'disabled', 'verification_required')",
            name="ck_company_sources_status",
        ),
        CheckConstraint(
            "verification_status IN ('unverified', 'pending', 'verified', 'rejected')",
            name="ck_company_sources_verification_status",
        ),
        CheckConstraint(
            "NOT automation_available OR "
            "(verification_status = 'verified' AND verified_public_identifier IS NOT NULL)",
            name="ck_company_sources_automation_requires_verification",
        ),
        CheckConstraint(
            "status != 'automated' OR "
            "(automation_available AND verification_status = 'verified' "
            "AND verified_public_identifier IS NOT NULL)",
            name="ck_company_sources_automated_requires_verified_identifier",
        ),
        CheckConstraint(
            "status != 'manual' OR NOT automation_available",
            name="ck_company_sources_manual_not_automated",
        ),
        CheckConstraint(
            "NOT is_active OR "
            "(status IN ('automated', 'manual') AND verification_status = 'verified')",
            name="ck_company_sources_active_status",
        ),
        CheckConstraint(
            "verification_status != 'verified' OR "
            "(verified_at IS NOT NULL AND verification_source_url IS NOT NULL "
            "AND length(trim(verification_source_url)) > 0)",
            name="ck_company_sources_verified_evidence",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_name: Mapped[str] = mapped_column(String(300), nullable=False)
    official_career_website_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    source_key: Mapped[str] = mapped_column(String(40), nullable=False)
    source_name: Mapped[str] = mapped_column(String(120), nullable=False)
    ats_provider: Mapped[str | None] = mapped_column(String(80))
    integration_method: Mapped[str] = mapped_column(String(80), nullable=False, default="unknown")
    verified_public_identifier: Mapped[str | None] = mapped_column(String(200))
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="unverified", server_default="unverified"
    )
    verification_source_url: Mapped[str | None] = mapped_column(String(2048))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    automation_available: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="verification_required", server_default="verification_required"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    last_successful_fetch: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(300))


Index(
    "uq_company_sources_verified_identifier",
    CompanySource.source_key,
    CompanySource.verified_public_identifier,
    unique=True,
    postgresql_where=CompanySource.verified_public_identifier.is_not(None),
    sqlite_where=CompanySource.verified_public_identifier.is_not(None),
)
Index(
    "uq_company_sources_candidate_website",
    CompanySource.source_key,
    CompanySource.official_career_website_url,
    unique=True,
    postgresql_where=CompanySource.verified_public_identifier.is_(None),
    sqlite_where=CompanySource.verified_public_identifier.is_(None),
)
Index("ix_company_sources_source_key", CompanySource.source_key)
Index("ix_company_sources_status_active", CompanySource.status, CompanySource.is_active)
