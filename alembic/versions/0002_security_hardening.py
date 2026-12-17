"""Add authenticated users and audit identity links; enforce contact parent integrity."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_security"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("role", sa.String(length=16), server_default="owner", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'approver', 'viewer')", name="ck_users_role"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.add_column("approvals", sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("approvals", sa.Column("decided_by_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_approvals_requested_by_user_id_users", "approvals", "users", ["requested_by_user_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_approvals_decided_by_user_id_users", "approvals", "users", ["decided_by_user_id"], ["id"], ondelete="SET NULL")
    op.alter_column("approvals", "requested_by", type_=sa.String(length=320), existing_type=sa.String(length=100), existing_nullable=False)
    op.alter_column("approvals", "decided_by", type_=sa.String(length=320), existing_type=sa.String(length=100), existing_nullable=True)
    op.add_column("approval_audit_events", sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_approval_audit_events_actor_user_id_users", "approval_audit_events", "users", ["actor_user_id"], ["id"], ondelete="SET NULL")
    op.alter_column("approval_audit_events", "actor", type_=sa.String(length=320), existing_type=sa.String(length=100), existing_nullable=False)
    op.create_check_constraint("ck_recruiter_contact_has_parent", "recruiter_contacts", "job_id IS NOT NULL OR application_id IS NOT NULL")


def downgrade() -> None:
    op.drop_constraint("ck_recruiter_contact_has_parent", "recruiter_contacts", type_="check")
    op.alter_column("approval_audit_events", "actor", type_=sa.String(length=100), existing_type=sa.String(length=320), existing_nullable=False)
    op.drop_constraint("fk_approval_audit_events_actor_user_id_users", "approval_audit_events", type_="foreignkey")
    op.drop_column("approval_audit_events", "actor_user_id")
    op.alter_column("approvals", "decided_by", type_=sa.String(length=100), existing_type=sa.String(length=320), existing_nullable=True)
    op.alter_column("approvals", "requested_by", type_=sa.String(length=100), existing_type=sa.String(length=320), existing_nullable=False)
    op.drop_constraint("fk_approvals_decided_by_user_id_users", "approvals", type_="foreignkey")
    op.drop_constraint("fk_approvals_requested_by_user_id_users", "approvals", type_="foreignkey")
    op.drop_column("approvals", "decided_by_user_id")
    op.drop_column("approvals", "requested_by_user_id")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
