"""Persist case agent checkpoints and approval history."""

from alembic import op
import sqlalchemy as sa

revision = "0004_workflow_runs"
down_revision = "0003_document_versions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("case_id", sa.Text(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("step", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.Column("lease_id", sa.Text()),
        sa.Column("lease_until", sa.Float()),
        sa.Column("state", sa.JSON(), nullable=False),
    )
    op.create_index("ix_workflow_runs_case", "workflow_runs", ["case_id", "created_at"])
    op.create_index("ix_workflow_runs_queue", "workflow_runs", ["status", "lease_until", "created_at"])


def downgrade():
    op.drop_table("workflow_runs")
