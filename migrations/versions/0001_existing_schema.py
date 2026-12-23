"""Create or adopt the existing Caseleaf tables."""

from alembic import op
import sqlalchemy as sa

revision = "0001_existing_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    schema = sa.inspect(op.get_bind())
    tables = set(schema.get_table_names())

    if "cases" not in tables:
        op.create_table(
            "cases",
            sa.Column("id", sa.Text(), primary_key=True, nullable=True),
            sa.Column("name", sa.Text()),
        )

    if "docs" not in tables:
        op.create_table(
            "docs",
            sa.Column("id", sa.Text(), primary_key=True, nullable=True),
            sa.Column("cid", sa.Text()),
            sa.Column("kind", sa.Text()),
            sa.Column("name", sa.Text()),
            sa.Column("body", sa.Text()),
            sa.Column("source_hash", sa.Text()),
            sa.Column("extraction", sa.Text()),
        )
    else:
        columns = {column["name"] for column in schema.get_columns("docs")}
        for name in ("source_hash", "extraction"):
            if name not in columns:
                op.add_column("docs", sa.Column(name, sa.Text()))

    if "events" not in tables:
        op.create_table(
            "events",
            sa.Column("cid", sa.Text()),
            sa.Column("msg", sa.Text()),
            sa.Column("at", sa.Text()),
        )

    if "upload_drafts" not in tables:
        op.create_table(
            "upload_drafts",
            sa.Column("token", sa.Text(), primary_key=True, nullable=True),
            sa.Column("cid", sa.Text(), nullable=False),
            sa.Column("kind", sa.Text(), nullable=False),
            sa.Column("name", sa.Text(), nullable=False),
            sa.Column("source_hash", sa.Text(), nullable=False),
            sa.Column("extraction", sa.Text(), nullable=False),
            sa.Column("expires", sa.Integer(), nullable=False),
        )


def downgrade():
    raise NotImplementedError("The baseline can adopt existing data and cannot be safely reversed.")
