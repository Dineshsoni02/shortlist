"""Organisations, sign-in, hiring jobs, files and the task queue, with row-level security.

Revision ID: 0001
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TENANT = "org_id = nullif(current_setting('app.org_id', true), '')::uuid"

TABLES = """
CREATE TABLE orgs (
  id uuid PRIMARY KEY, name text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE users (
  id uuid PRIMARY KEY,
  org_id uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  email text NOT NULL UNIQUE CHECK (email = lower(email)),
  password_hash text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id));

CREATE TABLE sessions (
  id uuid PRIMARY KEY,
  org_id uuid NOT NULL, user_id uuid NOT NULL,
  token_hash text NOT NULL UNIQUE, csrf_token text NOT NULL,
  expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (org_id, user_id) REFERENCES users(org_id, id) ON DELETE CASCADE);
CREATE INDEX ix_sessions_user ON sessions (org_id, user_id);
CREATE INDEX ix_sessions_expires ON sessions (expires_at);

CREATE TABLE jobs (
  id uuid PRIMARY KEY,
  org_id uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  seq bigint GENERATED ALWAYS AS IDENTITY,
  title text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
  description text NOT NULL CHECK (length(description) <= 20000),
  created_by uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, created_by) REFERENCES users(org_id, id));
CREATE INDEX ix_jobs_org_seq ON jobs (org_id, seq);
CREATE INDEX ix_jobs_created_by ON jobs (org_id, created_by);

CREATE TABLE consents (
  id uuid PRIMARY KEY, org_id uuid NOT NULL, job_id uuid NOT NULL, user_id uuid NOT NULL,
  statement text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs(org_id, id) ON DELETE CASCADE,
  FOREIGN KEY (org_id, user_id) REFERENCES users(org_id, id));
CREATE INDEX ix_consents_job ON consents (org_id, job_id);
CREATE INDEX ix_consents_user ON consents (org_id, user_id);

CREATE TABLE resume_files (
  id uuid PRIMARY KEY,
  org_id uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  sha256 text NOT NULL, size_bytes integer NOT NULL,
  kind text NOT NULL CHECK (kind IN ('pdf', 'docx')),
  storage_key uuid NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  UNIQUE (org_id, sha256));

CREATE TABLE candidates (
  id uuid PRIMARY KEY, org_id uuid NOT NULL,
  seq bigint GENERATED ALWAYS AS IDENTITY,
  job_id uuid NOT NULL, resume_file_id uuid NOT NULL, filename bytea NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  UNIQUE (org_id, job_id, resume_file_id),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs(org_id, id) ON DELETE CASCADE,
  FOREIGN KEY (org_id, resume_file_id) REFERENCES resume_files(org_id, id) ON DELETE CASCADE);
CREATE INDEX ix_candidates_job_seq ON candidates (org_id, job_id, seq);
CREATE INDEX ix_candidates_file ON candidates (org_id, resume_file_id);

CREATE TABLE processing_jobs (
  id uuid PRIMARY KEY, org_id uuid NOT NULL, resume_file_id uuid NOT NULL,
  status text NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
  stage text NOT NULL, progress integer NOT NULL CHECK (progress BETWEEN 0 AND 100),
  attempts integer NOT NULL, max_attempts integer NOT NULL,
  run_after timestamptz NOT NULL,
  locked_by text, lease_expires_at timestamptz, reason text,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, resume_file_id),
  CHECK ((status = 'running') = (locked_by IS NOT NULL AND lease_expires_at IS NOT NULL)),
  FOREIGN KEY (org_id, resume_file_id) REFERENCES resume_files(org_id, id) ON DELETE CASCADE);
CREATE INDEX ix_processing_due ON processing_jobs (run_after, created_at)
  WHERE status IN ('queued', 'running');

CREATE TABLE job_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id uuid NOT NULL, job_id uuid NOT NULL, candidate_id uuid NOT NULL,
  status text NOT NULL, stage text NOT NULL, progress integer NOT NULL, reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (org_id, candidate_id) REFERENCES candidates(org_id, id) ON DELETE CASCADE);
CREATE INDEX ix_job_events_stream ON job_events (org_id, job_id, id);
CREATE INDEX ix_job_events_candidate ON job_events (org_id, candidate_id);

CREATE TABLE idempotency_keys (
  org_id uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  key text NOT NULL CHECK (length(key) BETWEEN 8 AND 200),
  request_hash text NOT NULL, response jsonb, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, key));

CREATE TABLE audit_log (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  actor text NOT NULL, action text NOT NULL, subject_id uuid,
  created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX ix_audit_org ON audit_log (org_id, id);

CREATE TABLE worker_heartbeats (worker_id text PRIMARY KEY, seen_at timestamptz NOT NULL);
"""

TENANT_TABLES = [
    "users", "sessions", "jobs", "consents", "resume_files", "candidates",
    "processing_jobs", "job_events", "idempotency_keys", "audit_log",
]  # fmt: skip

GRANTS = """
GRANT USAGE ON SCHEMA public TO shortlist_app, shortlist_worker;
GRANT SELECT ON orgs, users TO shortlist_app;
GRANT SELECT, INSERT, DELETE ON sessions TO shortlist_app;
GRANT SELECT, INSERT ON jobs, consents, candidates, job_events TO shortlist_app;
-- UPDATE is needed for SELECT ... FOR UPDATE, which orders uploads against the worker.
GRANT SELECT, INSERT, UPDATE ON resume_files TO shortlist_app, shortlist_worker;
GRANT SELECT, INSERT ON processing_jobs TO shortlist_app;
GRANT SELECT, INSERT, UPDATE ON idempotency_keys TO shortlist_app;
GRANT INSERT ON audit_log TO shortlist_app, shortlist_worker;   -- append only
GRANT SELECT ON worker_heartbeats TO shortlist_app;

GRANT SELECT, UPDATE ON processing_jobs TO shortlist_worker;
GRANT SELECT ON candidates TO shortlist_worker;
GRANT SELECT, INSERT ON job_events TO shortlist_worker;
GRANT SELECT, INSERT, UPDATE, DELETE ON worker_heartbeats TO shortlist_worker;
"""


def upgrade() -> None:
    op.execute(TABLES)
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant ON {table} USING ({TENANT}) WITH CHECK ({TENANT})")
    op.execute("ALTER TABLE orgs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE orgs FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant ON orgs USING "
        "(id = nullif(current_setting('app.org_id', true), '')::uuid)"
    )
    # Before sign-in the organisation is unknown. These two read-only policies each show
    # exactly one row, and only to a caller who already holds its email or session token.
    op.execute(
        "CREATE POLICY sign_in ON users FOR SELECT TO shortlist_app "
        "USING (email = nullif(current_setting('app.login_email', true), ''))"
    )
    op.execute(
        "CREATE POLICY by_token ON sessions FOR SELECT TO shortlist_app "
        "USING (token_hash = nullif(current_setting('app.session_hash', true), ''))"
    )
    # The worker picks tasks for every organisation, but sees only the queue this way.
    # To read a file or write a result it must set the organisation like everyone else.
    op.execute(
        "CREATE POLICY queue ON processing_jobs TO shortlist_worker USING (true) WITH CHECK (true)"
    )
    op.execute(GRANTS)


def downgrade() -> None:
    for table in [
        "worker_heartbeats", "audit_log", "idempotency_keys", "job_events", "processing_jobs",
        "candidates", "resume_files", "consents", "jobs", "sessions", "users", "orgs",
    ]:  # fmt: skip
        op.execute(f"DROP TABLE {table}")
