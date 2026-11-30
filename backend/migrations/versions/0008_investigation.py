"""Persist bounded Phase 3 investigation and confirmation state."""

from alembic import op

revision = "0008_investigation"
down_revision = "0007_evidence"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE step_executions ADD CONSTRAINT step_executions_allowed_steps
        CHECK (
            (step_key = 'record_intake' AND sequence = 1 AND outcome = 'intake_recorded' AND next_node = 'confirm_intake')
            OR (step_key = 'resume_clarification' AND sequence = 2 AND outcome = 'manual_handoff' AND next_node = '__end__')
            OR (step_key = 'investigate' AND sequence = 2 AND outcome IN ('clarification','guidance','manual_handoff') AND next_node = '__end__')
            OR (step_key = 'investigate_reply' AND sequence = 3 AND outcome IN ('guidance','manual_handoff') AND next_node = '__end__')
            OR (step_key = 'confirm_guidance' AND sequence IN (3,4) AND outcome IN ('confirmed','manual_handoff') AND next_node = '__end__')
        );
        ALTER TABLE step_executions DROP CONSTRAINT step_executions_foundation_steps;
        ALTER TABLE graph_checkpoints DROP CONSTRAINT graph_checkpoints_watermark_check,
            ADD CONSTRAINT graph_checkpoints_watermark_check CHECK (watermark BETWEEN 0 AND 4);
        ALTER TABLE human_waits DROP CONSTRAINT human_waits_run_id_key;
        CREATE UNIQUE INDEX human_waits_one_open ON human_waits (run_id) WHERE outcome IS NULL;
        ALTER TABLE human_waits ADD COLUMN kind text NOT NULL DEFAULT 'clarification'
            CHECK (kind IN ('clarification', 'confirmation'));
        ALTER TABLE human_waits ADD CONSTRAINT human_waits_one_per_kind UNIQUE (run_id, kind);
        ALTER TABLE human_waits ADD COLUMN confirmed boolean,
            ADD CHECK (confirmed IS NULL OR (kind = 'confirmation' AND outcome = 'reply'));
        ALTER TABLE domain_events DROP CONSTRAINT domain_events_type_check,
            ADD CONSTRAINT domain_events_type_check CHECK (type IN (
                'submitted','message_added','assigned','triage_overridden','resolve','close','cancel','reopen',
                'clarification_requested','clarification_received','clarification_expired','wait_invalidated',
                'confirmation_requested','confirmation_received','confirmation_expired','investigation_escalated'
            ));
        CREATE TRIGGER lock_evidence_publication BEFORE INSERT OR UPDATE OR DELETE ON evidence_documents
            FOR EACH ROW EXECUTE FUNCTION lock_ticket_access_policy();
        CREATE TABLE investigation_attempts (
            run_id uuid PRIMARY KEY REFERENCES workflow_runs,
            fence bigint NOT NULL,
            outcome text CHECK (outcome IN ('guidance', 'manual_handoff')),
            reason text,
            source_id text,
            version integer,
            chunk_id uuid REFERENCES evidence_chunks,
            CHECK ((source_id IS NULL) = (chunk_id IS NULL) AND (version IS NULL) = (chunk_id IS NULL)),
            CHECK ((outcome = 'guidance') = (chunk_id IS NOT NULL)),
            CHECK ((outcome IS NULL) = (reason IS NULL))
        );
    """)


def downgrade():
    raise RuntimeError("Restore a pre-investigation backup to preserve recorded investigation history.")
