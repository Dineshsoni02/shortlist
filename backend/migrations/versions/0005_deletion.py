"""Deleting for good: what was deleted is noted by the database itself, so no path is missed.
Also short-lived demo organisations.

Revision ID: 0005
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TABLES = """
ALTER TABLE orgs ADD COLUMN expires_at timestamptz;  -- set for a demo only
CREATE INDEX ix_orgs_expires ON orgs (expires_at) WHERE expires_at IS NOT NULL;

-- One row per deleted thing: random ids, nothing about a person. The worker removes the file,
-- adds the line to the deletion log that a restore reads, and then removes the row.
CREATE TABLE deletions (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind text NOT NULL, subject uuid NOT NULL, storage_key uuid,
  created_at timestamptz NOT NULL DEFAULT now());

-- Triggers, not application code: rows also go by cascade, when a job or a demo is deleted.
CREATE FUNCTION note_deletion() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO deletions (kind, subject, storage_key)
  VALUES (TG_TABLE_NAME, OLD.id, (to_jsonb(OLD) ->> 'storage_key')::uuid);
  RETURN NULL;
END $$;
CREATE TRIGGER note_deletion AFTER DELETE ON orgs
  FOR EACH ROW EXECUTE FUNCTION note_deletion();
CREATE TRIGGER note_deletion AFTER DELETE ON jobs
  FOR EACH ROW EXECUTE FUNCTION note_deletion();
CREATE TRIGGER note_deletion AFTER DELETE ON candidates
  FOR EACH ROW EXECUTE FUNCTION note_deletion();
CREATE TRIGGER note_deletion AFTER DELETE ON resume_files
  FOR EACH ROW EXECUTE FUNCTION note_deletion();

-- A paused decision has no organisation column of its own, so it goes with its approval.
CREATE FUNCTION forget_thread() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  DELETE FROM checkpoints.checkpoint_writes WHERE thread_id = OLD.thread_id::text;
  DELETE FROM checkpoints.checkpoint_blobs WHERE thread_id = OLD.thread_id::text;
  DELETE FROM checkpoints.checkpoints WHERE thread_id = OLD.thread_id::text;
  RETURN NULL;
END $$;
CREATE TRIGGER forget_thread AFTER DELETE ON approvals
  FOR EACH ROW EXECUTE FUNCTION forget_thread();

GRANT INSERT ON deletions TO shortlist_app;
-- UPDATE is what SELECT ... FOR UPDATE needs.
GRANT UPDATE (title) ON jobs TO shortlist_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON deletions TO shortlist_worker;

GRANT DELETE ON jobs, candidates, resume_files, idempotency_keys, orgs TO shortlist_app;
GRANT DELETE ON jobs, candidates, resume_files, idempotency_keys, sessions, orgs
  TO shortlist_worker;
GRANT SELECT ON orgs, sessions, jobs, idempotency_keys TO shortlist_worker;

-- The API may create and delete demo organisations, and no others.
GRANT INSERT ON orgs, users TO shortlist_app;
CREATE POLICY only_demo_new ON orgs AS RESTRICTIVE FOR INSERT TO shortlist_app
  WITH CHECK (expires_at IS NOT NULL AND expires_at < now() + interval '1 day');
CREATE POLICY only_demo_gone ON orgs AS RESTRICTIVE FOR DELETE TO shortlist_app
  USING (expires_at IS NOT NULL);
-- A demo user has no password, so nobody can sign in as one later.
CREATE POLICY only_demo_new ON users AS RESTRICTIVE FOR INSERT TO shortlist_app
  WITH CHECK (password_hash = '');

-- The worker goes through the organisations one by one. Inside each it is bound like the API.
CREATE POLICY every_org ON orgs FOR SELECT TO shortlist_worker USING (true);
CREATE POLICY only_expired ON orgs AS RESTRICTIVE FOR DELETE TO shortlist_worker
  USING (expires_at < now());
"""


def upgrade() -> None:
    op.execute(TABLES)


def downgrade() -> None:
    op.execute("""
DROP POLICY only_expired ON orgs;
DROP POLICY every_org ON orgs;
DROP POLICY only_demo_new ON users;
DROP POLICY only_demo_gone ON orgs;
DROP POLICY only_demo_new ON orgs;
REVOKE UPDATE (title) ON jobs FROM shortlist_app;
REVOKE INSERT ON orgs, users FROM shortlist_app;
REVOKE SELECT ON orgs, sessions, jobs, idempotency_keys FROM shortlist_worker;
REVOKE DELETE ON jobs, candidates, resume_files, idempotency_keys, sessions, orgs
  FROM shortlist_worker;
REVOKE DELETE ON jobs, candidates, resume_files, idempotency_keys, orgs FROM shortlist_app;
DROP TRIGGER forget_thread ON approvals;
DROP FUNCTION forget_thread();
DROP TRIGGER note_deletion ON orgs;
DROP TRIGGER note_deletion ON jobs;
DROP TRIGGER note_deletion ON candidates;
DROP TRIGGER note_deletion ON resume_files;
DROP FUNCTION note_deletion();
DROP TABLE deletions;
ALTER TABLE orgs DROP COLUMN expires_at;
""")
