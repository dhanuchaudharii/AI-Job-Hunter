"""Add persistent company source registry."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0009_company_source_registry"
down_revision = "0008_private_record_ownership"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "company_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_name", sa.String(length=300), nullable=False),
        sa.Column("official_career_website_url", sa.String(length=2048), nullable=False),
        sa.Column("source_key", sa.String(length=40), nullable=False),
        sa.Column("source_name", sa.String(length=120), nullable=False),
        sa.Column("ats_provider", sa.String(length=80), nullable=True),
        sa.Column("integration_method", sa.String(length=80), nullable=False, server_default="unknown"),
        sa.Column("verified_public_identifier", sa.String(length=200), nullable=True),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="unverified"),
        sa.Column("verification_source_url", sa.String(length=2048), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("automation_available", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="verification_required"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_successful_fetch", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "length(trim(company_name)) > 0 "
            "AND length(trim(official_career_website_url)) > 0 "
            "AND length(trim(source_key)) > 0 "
            "AND length(trim(source_name)) > 0 "
            "AND length(trim(integration_method)) > 0",
            name="ck_company_sources_required_text",
        ),
        sa.CheckConstraint("source_key = lower(source_key)", name="ck_company_sources_source_key_normalized"),
        sa.CheckConstraint(
            "status IN ('automated', 'manual', 'pending_authorization', 'unsupported', "
            "'disabled', 'verification_required')",
            name="ck_company_sources_status",
        ),
        sa.CheckConstraint(
            "verification_status IN ('unverified', 'pending', 'verified', 'rejected')",
            name="ck_company_sources_verification_status",
        ),
        sa.CheckConstraint(
            "NOT automation_available OR "
            "(verification_status = 'verified' AND verified_public_identifier IS NOT NULL)",
            name="ck_company_sources_automation_requires_verification",
        ),
        sa.CheckConstraint(
            "status != 'automated' OR "
            "(automation_available AND verification_status = 'verified' "
            "AND verified_public_identifier IS NOT NULL)",
            name="ck_company_sources_automated_requires_verified_identifier",
        ),
        sa.CheckConstraint(
            "status != 'manual' OR NOT automation_available",
            name="ck_company_sources_manual_not_automated",
        ),
        sa.CheckConstraint(
            "NOT is_active OR "
            "(status IN ('automated', 'manual') AND verification_status = 'verified')",
            name="ck_company_sources_active_status",
        ),
        sa.CheckConstraint(
            "verification_status != 'verified' OR "
            "(verified_at IS NOT NULL AND verification_source_url IS NOT NULL "
            "AND length(trim(verification_source_url)) > 0)",
            name="ck_company_sources_verified_evidence",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_company_sources_verified_identifier",
        "company_sources",
        ["source_key", "verified_public_identifier"],
        unique=True,
        postgresql_where=sa.text("verified_public_identifier IS NOT NULL"),
    )
    op.create_index(
        "uq_company_sources_candidate_website",
        "company_sources",
        ["source_key", "official_career_website_url"],
        unique=True,
        postgresql_where=sa.text("verified_public_identifier IS NULL"),
    )
    op.create_index("ix_company_sources_source_key", "company_sources", ["source_key"])
    op.create_index("ix_company_sources_status_active", "company_sources", ["status", "is_active"])


def downgrade() -> None:
    op.drop_index("ix_company_sources_status_active", table_name="company_sources")
    op.drop_index("ix_company_sources_source_key", table_name="company_sources")
    op.drop_index("uq_company_sources_candidate_website", table_name="company_sources")
    op.drop_index("uq_company_sources_verified_identifier", table_name="company_sources")
    op.drop_table("company_sources")
