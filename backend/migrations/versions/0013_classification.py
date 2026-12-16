"""Keep versioned category observations separate from resolution decisions."""
from alembic import op

revision = "0013_classification"
down_revision = "0012_semantic_intake"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE workflow_runs ADD COLUMN classification_log jsonb NOT NULL DEFAULT '[]'")


def downgrade():
    op.execute("ALTER TABLE workflow_runs DROP COLUMN classification_log")
