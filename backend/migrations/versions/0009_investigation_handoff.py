"""Store confidence signals and permit an internal clarification response."""

from alembic import op

revision = "0009_investigation_handoff"
down_revision = "0008_investigation"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE ticket_messages ADD COLUMN engineer_suggestion boolean NOT NULL DEFAULT false,
            DROP CONSTRAINT ticket_messages_check,
            ADD CONSTRAINT ticket_messages_advanced_wait_has_id
                CHECK (NOT advanced_wait OR (wait_id IS NOT NULL AND (audience = 'public' OR engineer_suggestion))),
            ADD CONSTRAINT ticket_messages_engineer_suggestion_check
                CHECK (NOT engineer_suggestion OR (audience = 'internal' AND advanced_wait));
        ALTER TABLE investigation_attempts ADD COLUMN confidence double precision
            CHECK (confidence BETWEEN 0 AND 1);
    """)


def downgrade():
    raise RuntimeError("Restore a backup to preserve engineer suggestion history.")
