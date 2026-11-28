"""Saved cases in PostgreSQL. Plain SQL, no ORM; config.py stays untouched on purpose."""

import os

import psycopg
from dotenv import dotenv_values
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

DEFAULT_URL = "postgresql://patent:patent@127.0.0.1:5432/patent_review"
STATUSES = ("open", "in_progress", "responded", "closed")
META = "id, analysis_id, title, jurisdiction, status, deadline, created_at"


def _document_field(kind, field):
    """One source_metadata field of the case's first document of `kind` (patent / office_action)."""
    return (
        f"(SELECT d->'source_metadata'->>'{field}' FROM jsonb_array_elements(result->'documents') d"
        f" WHERE d->>'kind' = '{kind}' LIMIT 1)"
    )


# The list columns, read out of `result` once per case (at save, or once for older rows) into
# cases.summary; the list then never unpacks the multi-MB result jsonb.
SUMMARY = (
    "jsonb_build_object("
    "'direct_count', jsonb_array_length(coalesce(result->'claim_summary'->'direct_rejected_claims', '[]')),"
    "'direct_claims', coalesce(result->'claim_summary'->'direct_rejected_claims', '[]'),"
    "'rejection_count', jsonb_array_length(result->'rejections'),"
    # Distinct statutes so the list can name the rejection (진보성 결여 …), not just count it.
    "'statutes', to_jsonb(ARRAY(SELECT DISTINCT r->>'statute' FROM jsonb_array_elements(result->'rejections') r"
    " WHERE r->>'action_type' IS DISTINCT FROM 'objection')),"
    f"'application_number', {_document_field('patent', 'application_number')},"
    f"'invention_title', {_document_field('patent', 'title')},"
    f"'notice_date', {_document_field('office_action', 'document_date')})"
)

# ponytail: CREATE IF NOT EXISTS instead of migrations; add Alembic on the first schema change.
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS cases (
  id bigserial PRIMARY KEY,
  analysis_id text NOT NULL,
  title text NOT NULL,
  jurisdiction text NOT NULL CHECK (jurisdiction IN ('US', 'KR')),
  status text NOT NULL DEFAULT 'open' CHECK (status IN {STATUSES}),
  deadline date,
  created_at timestamptz NOT NULL DEFAULT now(),
  result jsonb NOT NULL,
  review jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS case_files (
  case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  document_id text NOT NULL,
  filename text NOT NULL,
  data bytea NOT NULL,
  PRIMARY KEY (case_id, document_id)
);
-- The attorney's per-issue choice (reference cases, direction, instructions). Never updated:
-- every confirmation is a new version so a draft always points at what it was written from.
CREATE TABLE IF NOT EXISTS selections (
  id bigserial PRIMARY KEY,
  case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  rejection_id text NOT NULL,
  version int NOT NULL,
  record jsonb NOT NULL,
  confirmed_by text NOT NULL,
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (case_id, rejection_id, version)
);
CREATE TABLE IF NOT EXISTS drafts (
  id bigserial PRIMARY KEY,
  case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  selection_id bigint NOT NULL REFERENCES selections ON DELETE CASCADE,
  provider text NOT NULL,
  model text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  response jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS advice (
  id bigserial PRIMARY KEY,
  case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  rejection_id text NOT NULL,
  claim_number int NOT NULL,
  provider text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  response jsonb NOT NULL
);
ALTER TABLE cases ADD COLUMN IF NOT EXISTS summary jsonb;
UPDATE cases SET summary = {SUMMARY} WHERE summary IS NULL;
CREATE INDEX IF NOT EXISTS cases_analysis_id ON cases (analysis_id);
CREATE INDEX IF NOT EXISTS drafts_case_id ON drafts (case_id);
CREATE INDEX IF NOT EXISTS drafts_selection_id ON drafts (selection_id);
CREATE INDEX IF NOT EXISTS advice_case_id ON advice (case_id);
"""
SELECTION = "id, case_id, rejection_id, version, record, confirmed_by, confirmed_at"
DRAFT = "id, case_id, selection_id, provider, model, created_at, response"
ADVICE = "id, case_id, rejection_id, claim_number, provider, created_at, response"
_ready = False


def connect():
    # ponytail: one connection per request; add psycopg_pool when concurrent users arrive.
    global _ready
    url = os.getenv("DATABASE_URL") or dotenv_values(".env").get("DATABASE_URL") or DEFAULT_URL
    conn = psycopg.connect(url, row_factory=dict_row, connect_timeout=5)
    if not _ready:
        with conn.transaction():
            conn.execute(SCHEMA)
        _ready = True
    return conn


def create_case(analysis_id, title, jurisdiction, result, review, files):
    with connect() as conn:
        case_id = conn.execute(
            "INSERT INTO cases (analysis_id, title, jurisdiction, result, review)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            [analysis_id, title, jurisdiction, Jsonb(result), Jsonb(review)],
        ).fetchone()["id"]
        conn.execute(f"UPDATE cases SET summary = {SUMMARY} WHERE id = %s", [case_id])
        for document_id, (filename, data) in files.items():
            conn.execute(
                "INSERT INTO case_files VALUES (%s, %s, %s, %s)",
                [case_id, document_id, filename, data],
            )
    return case_id


def list_cases():
    with connect() as conn:
        rows = conn.execute(
            f"SELECT {META}, summary FROM cases ORDER BY deadline ASC NULLS LAST, created_at DESC"
        ).fetchall()
    for row in rows:
        row.update(row.pop("summary") or {})
    return rows


def get_case(case_id):
    with connect() as conn:
        return conn.execute(
            f"SELECT {META}, result, review FROM cases WHERE id = %s", [case_id]
        ).fetchone()


def update_case(case_id, fields):
    if not fields:
        return get_meta(case_id)
    columns = ", ".join(f"{name} = %s" for name in fields)  # names come from a Pydantic model
    with connect() as conn:
        return conn.execute(
            f"UPDATE cases SET {columns} WHERE id = %s RETURNING {META}",
            [*fields.values(), case_id],
        ).fetchone()


def get_meta(case_id):
    with connect() as conn:
        return conn.execute(f"SELECT {META} FROM cases WHERE id = %s", [case_id]).fetchone()


def find_case(analysis_id):
    """The oldest case saved from this analysis, or None."""
    with connect() as conn:
        row = conn.execute(
            "SELECT id FROM cases WHERE analysis_id = %s ORDER BY id LIMIT 1", [analysis_id]
        ).fetchone()
    return row["id"] if row else None


def delete_case(case_id):
    with connect() as conn:
        return conn.execute("DELETE FROM cases WHERE id = %s", [case_id]).rowcount > 0


def get_file(case_id, document_id):
    with connect() as conn:
        return conn.execute(
            "SELECT filename, data FROM case_files WHERE case_id = %s AND document_id = %s",
            [case_id, document_id],
        ).fetchone()


def create_selection(case_id, rejection_id, record, confirmed_by):
    with connect() as conn, conn.transaction():
        # Lock the case row so two confirmations cannot take the same version number.
        conn.execute("SELECT id FROM cases WHERE id = %s FOR UPDATE", [case_id])
        return conn.execute(
            "INSERT INTO selections (case_id, rejection_id, version, record, confirmed_by)"
            " SELECT %s, %s, coalesce(max(version), 0) + 1, %s, %s FROM selections"
            f" WHERE case_id = %s AND rejection_id = %s RETURNING {SELECTION}",
            [case_id, rejection_id, Jsonb(record), confirmed_by, case_id, rejection_id],
        ).fetchone()


def list_selections(case_id):
    with connect() as conn:
        return conn.execute(
            f"SELECT {SELECTION} FROM selections WHERE case_id = %s"
            " ORDER BY rejection_id, version DESC",
            [case_id],
        ).fetchall()


def get_selection(case_id, selection_id):
    with connect() as conn:
        return conn.execute(
            f"SELECT {SELECTION} FROM selections WHERE case_id = %s AND id = %s",
            [case_id, selection_id],
        ).fetchone()


def create_draft(case_id, selection_id, provider, model, response):
    with connect() as conn:
        return conn.execute(
            "INSERT INTO drafts (case_id, selection_id, provider, model, response)"
            f" VALUES (%s, %s, %s, %s, %s) RETURNING {DRAFT}",
            [case_id, selection_id, provider, model, Jsonb(response)],
        ).fetchone()


def list_drafts(case_id):
    with connect() as conn:
        return conn.execute(
            f"SELECT {DRAFT} FROM drafts WHERE case_id = %s ORDER BY created_at DESC", [case_id]
        ).fetchall()


def create_advice(case_id, rejection_id, claim_number, provider, response):
    with connect() as conn:
        return conn.execute(
            "INSERT INTO advice (case_id, rejection_id, claim_number, provider, response)"
            f" VALUES (%s, %s, %s, %s, %s) RETURNING {ADVICE}",
            [case_id, rejection_id, claim_number, provider, Jsonb(response)],
        ).fetchone()


def list_advice(case_id):
    with connect() as conn:
        return conn.execute(
            f"SELECT {ADVICE} FROM advice WHERE case_id = %s ORDER BY created_at DESC", [case_id]
        ).fetchall()


def get_files(case_id):
    with connect() as conn:
        rows = conn.execute(
            "SELECT document_id, data FROM case_files WHERE case_id = %s", [case_id]
        ).fetchall()
    return {row["document_id"]: row["data"] for row in rows}
