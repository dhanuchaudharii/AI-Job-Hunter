"""Add user-owned, configurable job discovery preferences."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_job_preferences"
down_revision = "0003_resume_analysis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("target_roles", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("custom_job_titles", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("job_types", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("experience_levels", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("locations", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("work_modes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("enabled_sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("discovery_interval_minutes", sa.Integer(), server_default="720", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "discovery_interval_minutes >= 60 AND discovery_interval_minutes <= 10080",
            name="ck_job_preferences_interval_range",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_job_preferences_user_id", "job_preferences", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_job_preferences_user_id", table_name="job_preferences")
    op.drop_table("job_preferences")
