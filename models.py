"""SQLAlchemy table definitions for the existing Caseleaf data."""

from sqlalchemy import JSON, BigInteger, Column, Float, ForeignKey, Index, Integer, MetaData, Table, Text

metadata = MetaData()

# The existing SQLite TEXT primary keys do not have explicit NOT NULL constraints.
cases = Table(
    "cases", metadata,
    Column("id", Text, primary_key=True, nullable=True),
    Column("name", Text),
    Column("position", BigInteger),
)

docs = Table(
    "docs", metadata,
    Column("id", Text, primary_key=True, nullable=True),
    Column("cid", Text),
    Column("kind", Text),
    Column("name", Text),
    Column("body", Text),
    Column("source_hash", Text),
    Column("extraction", Text),
    Column("position", BigInteger),
    Column("current_version", Integer, nullable=False, server_default="1"),
)

document_versions = Table(
    "document_versions", metadata,
    Column("document_id", Text, ForeignKey("docs.id", ondelete="CASCADE"), primary_key=True),
    Column("number", Integer, primary_key=True),
    Column("origin", Text, nullable=False),
    Column("body", Text, nullable=False),
    Column("created_at", Text),
)

events = Table(
    "events", metadata,
    Column("cid", Text),
    Column("msg", Text),
    Column("at", Text),
    Column("position", BigInteger),
)

upload_drafts = Table(
    "upload_drafts", metadata,
    Column("token", Text, primary_key=True, nullable=True),
    Column("cid", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("source_hash", Text, nullable=False),
    Column("extraction", Text, nullable=False),
    Column("expires", Integer, nullable=False),
    Column("extracted_body", Text),
)

workflow_runs = Table(
    "workflow_runs", metadata,
    Column("id", Text, primary_key=True),
    Column("case_id", Text, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
    Column("status", Text, nullable=False),
    Column("step", Text, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("created_at", Float, nullable=False),
    Column("updated_at", Float, nullable=False),
    Column("lease_id", Text),
    Column("lease_until", Float),
    Column("state", JSON, nullable=False),
    Index("ix_workflow_runs_case", "case_id", "created_at"),
    Index("ix_workflow_runs_queue", "status", "lease_until", "created_at"),
)


def migration_metadata(dialect_name):
    if dialect_name == "sqlite":
        return metadata
    # PostgreSQL enforces NOT NULL on all primary keys. SQLite's legacy text
    # primary keys are reflected as nullable, so keep the original metadata there.
    postgres_metadata = MetaData()
    for table in metadata.tables.values():
        postgres_table = table.to_metadata(postgres_metadata)
        for column in postgres_table.primary_key:
            column.nullable = False
    return postgres_metadata
