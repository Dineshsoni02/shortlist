"""Decisions by a person: approvals, decisions, and a place for paused workflows.

Revision ID: 0004
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TENANT = "org_id = nullif(current_setting('app.org_id', true), '')::uuid"

TABLES = """
-- One question to a person. Its status changes once, from pending, by compare-and-set.
CREATE TABLE approvals (
  id uuid PRIMARY KEY, org_id uuid NOT NULL, candidate_id uuid NOT NULL,
  thread_id uuid NOT NULL UNIQUE,
  new_status text NOT NULL CHECK (new_status IN ('shortlisted', 'on_hold', 'rejected', 'undecided')),
  old_status text NOT NULL,
  args_hash text NOT NULL,
  status text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'approved', 'rejected', 'expired')),
  outcome text CHECK (outcome IN ('done', 'stopped', 'cancelled', 'expired')),
  reason text,
  requested_by uuid, decided_by uuid, decided_at timestamptz,
  expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  CHECK (outcome IS DISTINCT FROM 'done' OR status = 'approved'),
  FOREIGN KEY (org_id, candidate_id) REFERENCES candidates(org_id, id) ON DELETE CASCADE,
  FOREIGN KEY (org_id, requested_by) REFERENCES users(org_id, id) ON DELETE SET NULL (requested_by),
  FOREIGN KEY (org_id, decided_by) REFERENCES users(org_id, id) ON DELETE SET NULL (decided_by));
CREATE INDEX ix_approvals_candidate ON approvals (org_id, candidate_id);
CREATE INDEX ix_approvals_requested ON approvals (org_id, requested_by);
CREATE INDEX ix_approvals_decided ON approvals (org_id, decided_by);
CREATE INDEX ix_approvals_open ON approvals (expires_at) WHERE outcome IS NULL;

-- What people decided, in order. Rows are only added. The latest one is the status.
CREATE TABLE decisions (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id uuid NOT NULL, candidate_id uuid NOT NULL,
  approval_id uuid NOT NULL UNIQUE,  -- one approval, one decision
  status text NOT NULL, decided_by uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (org_id, candidate_id) REFERENCES candidates(org_id, id) ON DELETE CASCADE,
  FOREIGN KEY (org_id, approval_id) REFERENCES approvals(org_id, id) ON DELETE CASCADE,
  FOREIGN KEY (org_id, decided_by) REFERENCES users(org_id, id) ON DELETE SET NULL (decided_by));
CREATE INDEX ix_decisions_candidate ON decisions (org_id, candidate_id, id);
CREATE INDEX ix_decisions_decided ON decisions (org_id, decided_by);

-- The last line of defence: no code path can change a status that a person did not confirm.
CREATE FUNCTION require_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (
    SELECT FROM approvals a
    WHERE a.org_id = NEW.org_id AND a.id = NEW.approval_id AND a.candidate_id = NEW.candidate_id
      AND a.new_status = NEW.status AND a.status = 'approved'
      AND a.decided_by IS NOT NULL AND a.decided_by = NEW.decided_by
  ) THEN
    RAISE EXCEPTION 'a person has to confirm this decision first';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER only_confirmed BEFORE INSERT ON decisions
  FOR EACH ROW EXECUTE FUNCTION require_approval();

-- LangGraph makes its own tables in here (app.cli migrate). They have no organisation column,
-- so they hold ids only, and are reached only through a row in approvals.
CREATE SCHEMA checkpoints;
GRANT USAGE ON SCHEMA checkpoints TO shortlist_app, shortlist_worker;
ALTER DEFAULT PRIVILEGES IN SCHEMA checkpoints
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO shortlist_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA checkpoints
  GRANT SELECT, DELETE ON TABLES TO shortlist_worker;
"""

TENANT_TABLES = ["approvals", "decisions"]

GRANTS = """
GRANT SELECT, INSERT ON approvals, decisions TO shortlist_app;
GRANT UPDATE (status, outcome, reason, decided_by, decided_at) ON approvals TO shortlist_app;
GRANT SELECT ON approvals, decisions TO shortlist_worker;
GRANT UPDATE (status, outcome, reason) ON approvals TO shortlist_worker;
"""


def upgrade() -> None:
    op.execute(TABLES)
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant ON {table} USING ({TENANT}) WITH CHECK ({TENANT})")
    # The worker finds questions nobody answered in every organisation. To close one it must set
    # the organisation like everyone else.
    op.execute(
        "CREATE POLICY overdue ON approvals FOR SELECT TO shortlist_worker "
        "USING (outcome IS NULL AND expires_at < now())"
    )
    op.execute(GRANTS)


def downgrade() -> None:
    op.execute("DROP TABLE decisions")
    op.execute("DROP FUNCTION require_approval()")
    op.execute("DROP TABLE approvals")
    op.execute("DROP SCHEMA checkpoints CASCADE")
