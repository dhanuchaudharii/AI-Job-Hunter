"""Add owner-scoped candidate profiles and explainable preference matches."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0007_user_job_matches"
down_revision = "0006_discovery_retryable"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "candidate_profiles",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_candidate_profiles_user_id_users",
        "candidate_profiles", "users", ["user_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_index("ix_candidate_profiles_user_id", "candidate_profiles", ["user_id"])

    op.add_column("job_matches", sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column(
        "job_matches",
        sa.Column("match_status", sa.String(length=16), server_default="legacy", nullable=False),
    )
    op.add_column(
        "job_matches",
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_foreign_key(
        "fk_job_matches_user_id_users", "job_matches", "users", ["user_id"], ["id"], ondelete="RESTRICT"
    )
    op.create_index("ix_job_matches_user_id", "job_matches", ["user_id"])
    op.create_unique_constraint(
        "uq_job_match_user_resume_job", "job_matches", ["user_id", "resume_version_id", "job_id"]
    )
    op.create_check_constraint(
        "ck_job_match_status", "job_matches", "match_status IN ('confirmed', 'uncertain', 'excluded', 'legacy')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_job_match_status", "job_matches", type_="check")
    op.drop_constraint("uq_job_match_user_resume_job", "job_matches", type_="unique")
    op.drop_index("ix_job_matches_user_id", table_name="job_matches")
    op.drop_constraint("fk_job_matches_user_id_users", "job_matches", type_="foreignkey")
    op.drop_column("job_matches", "updated_at")
    op.drop_column("job_matches", "match_status")
    op.drop_column("job_matches", "user_id")
    op.drop_index("ix_candidate_profiles_user_id", table_name="candidate_profiles")
    op.drop_constraint("fk_candidate_profiles_user_id_users", "candidate_profiles", type_="foreignkey")
    op.drop_column("candidate_profiles", "user_id")
