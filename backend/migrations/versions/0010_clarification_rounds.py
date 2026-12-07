"""Persist bounded and replayable Phase 3 clarification rounds."""

from alembic import op

revision = "0010_clarification_rounds"
down_revision = "0009_investigation_handoff"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE human_waits DROP CONSTRAINT human_waits_one_per_kind,
            ADD COLUMN round_number smallint NOT NULL DEFAULT 1,
            ADD CONSTRAINT human_wait_round_bound CHECK (
                (kind = 'clarification' AND round_number BETWEEN 1 AND 5)
                OR (kind = 'confirmation' AND round_number = 1)),
            ADD CONSTRAINT human_wait_per_round UNIQUE (run_id, kind, round_number);

        ALTER TABLE step_executions DROP CONSTRAINT step_executions_allowed_steps,
            ADD COLUMN question text,
            ADD CONSTRAINT step_question_valid CHECK (
                question IS NULL OR (outcome = 'clarification' AND length(question) BETWEEN 1 AND 240)),
            ADD CONSTRAINT step_clarification_round_bound CHECK (outcome <> 'clarification' OR sequence <= 6),
            ADD CONSTRAINT step_executions_allowed_steps CHECK (
                (step_key = 'record_intake' AND sequence = 1 AND outcome = 'intake_recorded'
                    AND next_node = 'confirm_intake')
                OR (next_node = '__end__' AND (
                    (step_key = 'resume_clarification' AND sequence = 2 AND outcome = 'manual_handoff')
                    OR (outcome IN ('clarification','guidance','manual_handoff') AND (
                        (step_key = 'investigate' AND sequence = 2)
                        OR (step_key = 'investigate_reply' AND sequence = 3)
                        OR (sequence BETWEEN 4 AND 7 AND step_key = 'investigate_reply_' || sequence::text)))
                    OR (step_key = 'confirm_guidance' AND sequence BETWEEN 3 AND 8
                        AND outcome IN ('confirmed','manual_handoff'))
                ))
            );
        ALTER TABLE graph_checkpoints DROP CONSTRAINT graph_checkpoints_watermark_check,
            ADD CONSTRAINT graph_checkpoints_watermark_check CHECK (watermark BETWEEN 0 AND 8);
    """)


def downgrade():
    raise RuntimeError("Restore a backup to preserve recorded clarification rounds.")
