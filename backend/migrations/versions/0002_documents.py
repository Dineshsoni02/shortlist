"""What was read from each file: text, sections, fields with sources, flags, model spending.

Revision ID: 0002
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TENANT = "org_id = nullif(current_setting('app.org_id', true), '')::uuid"

TABLES = """
CREATE TABLE documents (
  org_id uuid NOT NULL, resume_file_id uuid NOT NULL,
  parser_version text NOT NULL, method text NOT NULL, pages integer NOT NULL,
  text bytea NOT NULL, blind_text bytea NOT NULL,
  needs_review boolean NOT NULL,
  checked_at timestamptz,  -- when a person confirmed the blind text
  experience_months integer NOT NULL CHECK (experience_months >= 0),
  experience_approximate boolean NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, resume_file_id),
  FOREIGN KEY (org_id, resume_file_id) REFERENCES resume_files(org_id, id) ON DELETE CASCADE);

CREATE TABLE resume_sections (
  org_id uuid NOT NULL, resume_file_id uuid NOT NULL, position integer NOT NULL,
  kind text NOT NULL, page integer NOT NULL,
  blind_start integer NOT NULL, blind_end integer NOT NULL CHECK (blind_end >= blind_start),
  PRIMARY KEY (org_id, resume_file_id, position),
  FOREIGN KEY (org_id, resume_file_id)
    REFERENCES documents(org_id, resume_file_id) ON DELETE CASCADE);

-- source_* point into the original text, blind_* into the blind text.
CREATE TABLE extracted_fields (
  org_id uuid NOT NULL, resume_file_id uuid NOT NULL,
  item integer NOT NULL, name text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('role', 'education', 'skill')),
  value bytea NOT NULL, page integer NOT NULL,
  source_start integer NOT NULL, source_end integer NOT NULL CHECK (source_end > source_start),
  blind_start integer NOT NULL, blind_end integer NOT NULL CHECK (blind_end > blind_start),
  PRIMARY KEY (org_id, resume_file_id, item, name),
  FOREIGN KEY (org_id, resume_file_id)
    REFERENCES documents(org_id, resume_file_id) ON DELETE CASCADE);

CREATE TABLE flags (
  org_id uuid NOT NULL, resume_file_id uuid NOT NULL, position integer NOT NULL,
  code text NOT NULL, page integer, detail bytea,
  PRIMARY KEY (org_id, resume_file_id, position),
  FOREIGN KEY (org_id, resume_file_id)
    REFERENCES documents(org_id, resume_file_id) ON DELETE CASCADE);

CREATE TABLE llm_usage (
  org_id uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  day date NOT NULL, usd numeric(12, 6) NOT NULL CHECK (usd >= 0),
  PRIMARY KEY (org_id, day));
"""

TENANT_TABLES = ["documents", "resume_sections", "extracted_fields", "flags", "llm_usage"]


def upgrade() -> None:
    op.execute(TABLES)
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant ON {table} USING ({TENANT}) WITH CHECK ({TENANT})")
    op.execute(
        "GRANT SELECT ON documents, resume_sections, extracted_fields, flags TO shortlist_app"
    )
    op.execute(
        "GRANT SELECT, INSERT ON documents, resume_sections, extracted_fields, flags "
        "TO shortlist_worker"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON llm_usage TO shortlist_worker")


def downgrade() -> None:
    for table in reversed(TENANT_TABLES):
        op.execute(f"DROP TABLE {table}")
