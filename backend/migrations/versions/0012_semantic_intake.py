"""Persist the bounded intake semantic decision on its workflow run."""
from alembic import op

revision = "0012_semantic_intake"
down_revision = "0011_knowledge_lifecycle"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE workflow_runs
          ADD COLUMN semantic_intake_attempted boolean NOT NULL DEFAULT false,
          ADD COLUMN semantic_human_requested boolean NOT NULL DEFAULT false
    """)


def downgrade():
    op.execute("""
        ALTER TABLE workflow_runs
          DROP COLUMN semantic_human_requested,
          DROP COLUMN semantic_intake_attempted
    """)
