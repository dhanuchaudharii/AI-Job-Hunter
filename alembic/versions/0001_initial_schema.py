"""Initial PostgreSQL schema snapshot for Module 2."""
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE candidate_profiles (
	id UUID NOT NULL, 
	full_name TEXT NOT NULL, 
	email TEXT NOT NULL, 
	phone TEXT, 
	location TEXT, 
	skills JSONB NOT NULL, 
	target_roles JSONB NOT NULL, 
	preferences JSONB NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id)
)""")

    op.execute("""CREATE TABLE jobs (
	id UUID NOT NULL, 
	source VARCHAR(40) NOT NULL, 
	external_id VARCHAR(200), 
	canonical_url VARCHAR(2048), 
	dedupe_key VARCHAR(64) NOT NULL, 
	title VARCHAR(300) NOT NULL, 
	company VARCHAR(300) NOT NULL, 
	location VARCHAR(300), 
	description TEXT NOT NULL, 
	requirements JSONB NOT NULL, 
	posted_at TIMESTAMP WITH TIME ZONE, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_job_source_external_id UNIQUE (source, external_id), 
	UNIQUE (canonical_url), 
	UNIQUE (dedupe_key)
)""")

    op.execute("""CREATE TABLE resumes (
	id UUID NOT NULL, 
	candidate_profile_id UUID NOT NULL, 
	label VARCHAR(160) NOT NULL, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(candidate_profile_id) REFERENCES candidate_profiles (id) ON DELETE RESTRICT
)""")

    op.execute("""CREATE TABLE resume_versions (
	id UUID NOT NULL, 
	resume_id UUID NOT NULL, 
	job_id UUID, 
	parent_version_id UUID, 
	version_number INTEGER NOT NULL, 
	version_type VARCHAR(16) NOT NULL, 
	file_format VARCHAR(8) NOT NULL, 
	original_filename TEXT NOT NULL, 
	storage_key VARCHAR(64) NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	file_size_bytes INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_resume_version_type_target CHECK ((version_type = 'original' AND job_id IS NULL AND parent_version_id IS NULL) OR (version_type = 'customized' AND job_id IS NOT NULL AND parent_version_id IS NOT NULL)), 
	CONSTRAINT ck_resume_version_format CHECK (file_format IN ('pdf', 'docx')), 
	CONSTRAINT ck_resume_version_positive_size CHECK (file_size_bytes > 0), 
	CONSTRAINT uq_resume_version_number UNIQUE (resume_id, version_number), 
	FOREIGN KEY(resume_id) REFERENCES resumes (id) ON DELETE RESTRICT, 
	FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE RESTRICT, 
	FOREIGN KEY(parent_version_id) REFERENCES resume_versions (id) ON DELETE RESTRICT, 
	UNIQUE (storage_key)
)""")

    op.execute("""CREATE INDEX ix_resume_versions_resume_id ON resume_versions (resume_id)""")

    op.execute("""CREATE TABLE applications (
	id UUID NOT NULL, 
	candidate_profile_id UUID NOT NULL, 
	job_id UUID NOT NULL, 
	resume_version_id UUID NOT NULL, 
	status VARCHAR(32) DEFAULT 'draft' NOT NULL, 
	notes TEXT, 
	submitted_at TIMESTAMP WITH TIME ZONE, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_application_candidate_job UNIQUE (candidate_profile_id, job_id), 
	CONSTRAINT ck_application_status CHECK (status IN ('draft', 'pending_approval', 'approved', 'submitted', 'rejected', 'withdrawn')), 
	FOREIGN KEY(candidate_profile_id) REFERENCES candidate_profiles (id) ON DELETE RESTRICT, 
	FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE RESTRICT, 
	FOREIGN KEY(resume_version_id) REFERENCES resume_versions (id) ON DELETE RESTRICT
)""")

    op.execute("""CREATE TABLE job_matches (
	id UUID NOT NULL, 
	resume_version_id UUID NOT NULL, 
	job_id UUID NOT NULL, 
	score NUMERIC(5, 2) NOT NULL, 
	score_breakdown JSONB NOT NULL, 
	explanation TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_job_match_score_range CHECK (score >= 0 AND score <= 100), 
	CONSTRAINT uq_job_match_resume_job UNIQUE (resume_version_id, job_id), 
	FOREIGN KEY(resume_version_id) REFERENCES resume_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE RESTRICT
)""")

    op.execute("""CREATE TABLE application_activity_events (
	id UUID NOT NULL, 
	application_id UUID NOT NULL, 
	event_type VARCHAR(64) NOT NULL, 
	details TEXT, 
	occurred_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE RESTRICT
)""")

    op.execute("""CREATE INDEX ix_application_activity_events_application_id ON application_activity_events (application_id)""")

    op.execute("""CREATE TABLE recruiter_contacts (
	id UUID NOT NULL, 
	job_id UUID, 
	application_id UUID, 
	full_name TEXT NOT NULL, 
	email TEXT NOT NULL, 
	phone TEXT, 
	title VARCHAR(200), 
	company VARCHAR(300), 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE RESTRICT, 
	FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE RESTRICT
)""")

    op.execute("""CREATE TABLE email_messages (
	id UUID NOT NULL, 
	application_id UUID NOT NULL, 
	contact_id UUID, 
	recipient_email TEXT NOT NULL, 
	subject TEXT NOT NULL, 
	body TEXT NOT NULL, 
	status VARCHAR(32) DEFAULT 'draft' NOT NULL, 
	gmail_message_id VARCHAR(255), 
	sent_at TIMESTAMP WITH TIME ZONE, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_email_message_status CHECK (status IN ('draft', 'pending_approval', 'approved', 'sent', 'cancelled')), 
	FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE RESTRICT, 
	FOREIGN KEY(contact_id) REFERENCES recruiter_contacts (id) ON DELETE RESTRICT, 
	UNIQUE (gmail_message_id)
)""")

    op.execute("""CREATE TABLE approvals (
	id UUID NOT NULL, 
	application_id UUID, 
	email_id UUID, 
	action VARCHAR(32) NOT NULL, 
	status VARCHAR(16) DEFAULT 'pending' NOT NULL, 
	requested_by VARCHAR(100) NOT NULL, 
	decided_by VARCHAR(100), 
	decision_reason TEXT, 
	requested_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	decided_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_approval_exactly_one_target CHECK ((application_id IS NOT NULL) <> (email_id IS NOT NULL)), 
	CONSTRAINT ck_approval_status CHECK (status IN ('pending', 'approved', 'rejected', 'revoked')), 
	CONSTRAINT ck_approval_action_target CHECK ((action = 'application_submit' AND application_id IS NOT NULL) OR (action = 'email_send' AND email_id IS NOT NULL)), 
	FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE RESTRICT, 
	FOREIGN KEY(email_id) REFERENCES email_messages (id) ON DELETE RESTRICT
)""")

    op.execute("""CREATE TABLE recruiter_responses (
	id UUID NOT NULL, 
	application_id UUID NOT NULL, 
	contact_id UUID NOT NULL, 
	email_id UUID, 
	message TEXT NOT NULL, 
	response_type VARCHAR(32) NOT NULL, 
	received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE RESTRICT, 
	FOREIGN KEY(contact_id) REFERENCES recruiter_contacts (id) ON DELETE RESTRICT, 
	FOREIGN KEY(email_id) REFERENCES email_messages (id) ON DELETE RESTRICT
)""")

    op.execute("""CREATE TABLE approval_audit_events (
	id UUID NOT NULL, 
	approval_id UUID NOT NULL, 
	event VARCHAR(32) NOT NULL, 
	actor VARCHAR(100) NOT NULL, 
	from_status VARCHAR(16), 
	to_status VARCHAR(16) NOT NULL, 
	reason TEXT, 
	occurred_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(approval_id) REFERENCES approvals (id) ON DELETE RESTRICT
)""")

    op.execute("""CREATE INDEX ix_approval_audit_events_approval_id ON approval_audit_events (approval_id)""")


def downgrade() -> None:
    op.drop_table("approval_audit_events")
    op.drop_table("recruiter_responses")
    op.drop_table("approvals")
    op.drop_table("email_messages")
    op.drop_table("recruiter_contacts")
    op.drop_table("application_activity_events")
    op.drop_table("job_matches")
    op.drop_table("applications")
    op.drop_table("resume_versions")
    op.drop_table("resumes")
    op.drop_table("jobs")
    op.drop_table("candidate_profiles")
