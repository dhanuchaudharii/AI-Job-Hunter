"""Persist retryability for sanitized discovery source errors."""
from alembic import op
import sqlalchemy as sa

revision = "0006_discovery_retryable"
down_revision = "0005_job_discovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "discovery_source_results",
        sa.Column("error_retryable", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("discovery_source_results", "error_retryable")
