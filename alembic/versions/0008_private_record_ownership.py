"""Add explicit recruiter-contact ownership and release legacy match uniqueness.

Existing recruiter contacts remain unowned unless their application relationship
provides an authenticated ownership path. Existing legacy matches remain unowned.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0008_private_record_ownership"
down_revision = "0007_user_job_matches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "recruiter_contacts",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_recruiter_contacts_user_id_users",
        "recruiter_contacts",
        "users",
        ["user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_recruiter_contacts_user_id", "recruiter_contacts", ["user_id"])
    op.drop_constraint("uq_job_match_resume_job", "job_matches", type_="unique")


def downgrade() -> None:
    op.create_unique_constraint(
        "uq_job_match_resume_job", "job_matches", ["resume_version_id", "job_id"]
    )
    op.drop_index("ix_recruiter_contacts_user_id", table_name="recruiter_contacts")
    op.drop_constraint("fk_recruiter_contacts_user_id_users", "recruiter_contacts", type_="foreignkey")
    op.drop_column("recruiter_contacts", "user_id")
