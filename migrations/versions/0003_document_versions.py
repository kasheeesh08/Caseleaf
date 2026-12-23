"""Retain document versions and backfill the first known saved text."""

from alembic import op
import sqlalchemy as sa

revision = "0003_document_versions"
down_revision = "0002_record_order"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("docs", sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("upload_drafts", sa.Column("extracted_body", sa.Text()))
    versions = op.create_table(
        "document_versions",
        sa.Column("document_id", sa.Text(), sa.ForeignKey("docs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text()),
    )
    docs = sa.table("docs", sa.column("id"), sa.column("body"))
    op.execute(versions.insert().from_select(
        ["document_id", "number", "origin", "body"],
        sa.select(docs.c.id, sa.literal(1), sa.literal("existing"), docs.c.body),
    ))


def downgrade():
    raise NotImplementedError("Downgrading would discard saved document history.")
