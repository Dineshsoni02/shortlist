"""Requirements, the check by a person, the scoring queue and the scores.

Revision ID: 0003
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TENANT = "org_id = nullif(current_setting('app.org_id', true), '')::uuid"

TABLES = """
ALTER TABLE documents ADD COLUMN checked_by uuid,
  ADD FOREIGN KEY (org_id, checked_by) REFERENCES users(org_id, id)
    ON DELETE SET NULL (checked_by),
  ADD CHECK (checked_by IS NULL OR checked_at IS NOT NULL);
CREATE INDEX ix_documents_checked_by ON documents (org_id, checked_by);

CREATE TABLE requirements (
  id uuid PRIMARY KEY, org_id uuid NOT NULL, job_id uuid NOT NULL,
  position integer NOT NULL,
  text text NOT NULL CHECK (length(text) BETWEEN 1 AND 300),
  must boolean NOT NULL, weight double precision NOT NULL CHECK (weight BETWEEN 0 AND 10),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs(org_id, id) ON DELETE CASCADE);
CREATE INDEX ix_requirements_job ON requirements (org_id, job_id, position);

-- One row per candidate waiting to be scored; gone once the scores are stored. A claim moves
-- run_after into the future, so a task whose worker died comes back by itself.
CREATE TABLE scoring_tasks (
  org_id uuid NOT NULL, candidate_id uuid NOT NULL,
  claim uuid, attempts integer NOT NULL DEFAULT 0, run_after timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, candidate_id),
  FOREIGN KEY (org_id, candidate_id) REFERENCES candidates(org_id, id) ON DELETE CASCADE);
CREATE INDEX ix_scoring_due ON scoring_tasks (run_after);

-- Every requirement against every passage. start and end point into the blind text.
CREATE TABLE pair_scores (
  org_id uuid NOT NULL, candidate_id uuid NOT NULL, requirement_id uuid NOT NULL,
  kind text NOT NULL, passage_start integer NOT NULL,
  passage_end integer NOT NULL CHECK (passage_end > passage_start),
  score double precision NOT NULL CHECK (score BETWEEN 0 AND 1),
  model_version text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, candidate_id, requirement_id, passage_start),
  FOREIGN KEY (org_id, candidate_id) REFERENCES candidates(org_id, id) ON DELETE CASCADE,
  FOREIGN KEY (org_id, requirement_id) REFERENCES requirements(org_id, id) ON DELETE CASCADE);
CREATE INDEX ix_pair_scores_requirement ON pair_scores (org_id, requirement_id);

-- The last line of defence: no code path can store a score for a resume nobody has checked.
CREATE FUNCTION require_checked() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (
    SELECT FROM candidates c JOIN documents d
      ON d.org_id = c.org_id AND d.resume_file_id = c.resume_file_id
    WHERE c.org_id = NEW.org_id AND c.id = NEW.candidate_id AND d.checked_at IS NOT NULL
  ) THEN
    RAISE EXCEPTION 'a person has to check this resume before it can be scored';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER only_checked BEFORE INSERT OR UPDATE ON pair_scores
  FOR EACH ROW EXECUTE FUNCTION require_checked();
"""

TENANT_TABLES = ["requirements", "scoring_tasks", "pair_scores"]

GRANTS = """
GRANT UPDATE (blind_text, checked_at, checked_by) ON documents TO shortlist_app;
GRANT UPDATE (value) ON extracted_fields TO shortlist_app;
GRANT UPDATE (detail) ON flags TO shortlist_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON requirements TO shortlist_app;
GRANT SELECT, INSERT, UPDATE ON scoring_tasks TO shortlist_app;
GRANT SELECT, DELETE ON pair_scores TO shortlist_app;
GRANT SELECT ON requirements TO shortlist_worker;
GRANT SELECT, UPDATE, DELETE ON scoring_tasks TO shortlist_worker;
GRANT SELECT, INSERT, DELETE ON pair_scores TO shortlist_worker;
"""


def upgrade() -> None:
    op.execute(TABLES)
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant ON {table} USING ({TENANT}) WITH CHECK ({TENANT})")
    op.execute(
        "CREATE POLICY queue ON scoring_tasks TO shortlist_worker USING (true) WITH CHECK (true)"
    )
    op.execute(GRANTS)


def downgrade() -> None:
    op.execute("REVOKE UPDATE (detail) ON flags FROM shortlist_app")
    op.execute("REVOKE UPDATE (value) ON extracted_fields FROM shortlist_app")
    op.execute("REVOKE UPDATE (blind_text, checked_at, checked_by) ON documents FROM shortlist_app")
    for table in reversed(TENANT_TABLES):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP FUNCTION require_checked()")
    op.execute("ALTER TABLE documents DROP COLUMN checked_by")
