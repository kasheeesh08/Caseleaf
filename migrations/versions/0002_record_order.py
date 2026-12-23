"""Persist the ordering Caseleaf previously read from SQLite rowids."""

from alembic import op
import sqlalchemy as sa

revision = "0002_record_order"
down_revision = "0001_existing_schema"
branch_labels = None
depends_on = None

ordered_tables = ("cases", "docs", "events")


def upgrade():
    sqlite = op.get_bind().dialect.name == "sqlite"
    for name in ordered_tables:
        op.add_column(name, sa.Column("position", sa.BigInteger()))
        if sqlite:
            op.execute(sa.text(f"UPDATE {name} SET position = rowid"))
        else:
            # PostgreSQL has no SQLite rowids. Use the physical order once if
            # the baseline adopted an existing, unversioned PostgreSQL table.
            op.execute(sa.text(f"""
                UPDATE {name} AS target SET position = ordered.position
                FROM (SELECT ctid, row_number() OVER (ORDER BY ctid) AS position FROM {name}) AS ordered
                WHERE target.ctid = ordered.ctid
            """))


def downgrade():
    for name in reversed(ordered_tables):
        op.drop_column(name, "position")
