"""Persist employee clarification waits and continuation outcomes."""

from alembic import op

revision = "0006_human_waits"
down_revision = "0005_worker_recovery"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE domain_events DROP CONSTRAINT domain_events_type_check;
        ALTER TABLE domain_events ADD CONSTRAINT domain_events_type_check CHECK (type IN (
            'submitted','message_added','assigned','triage_overridden','resolve','close','cancel','reopen',
            'clarification_requested','clarification_received','clarification_expired','wait_invalidated'
        ));
        ALTER TABLE domain_events ALTER COLUMN actor_id DROP NOT NULL;
        CREATE TABLE human_waits (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            ticket_id uuid NOT NULL,
            run_id uuid NOT NULL UNIQUE,
            generation bigint NOT NULL CHECK (generation > 0),
            opened_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            deadline timestamptz NOT NULL,
            outcome text CHECK (outcome IN ('reply','timeout','invalidated')),
            terminal_event_id uuid UNIQUE,
            CHECK ((outcome IS NULL) = (terminal_event_id IS NULL)),
            UNIQUE (ticket_id, id),
            FOREIGN KEY (organization_id, ticket_id, run_id)
                REFERENCES workflow_runs (organization_id, ticket_id, id),
            FOREIGN KEY (organization_id, ticket_id, terminal_event_id)
                REFERENCES domain_events (organization_id, ticket_id, id)
        );
        CREATE INDEX human_waits_due ON human_waits (deadline, id) WHERE outcome IS NULL;
        ALTER TABLE ticket_messages ADD COLUMN wait_id uuid,
            ADD COLUMN advanced_wait boolean NOT NULL DEFAULT false,
            ADD FOREIGN KEY (ticket_id, wait_id) REFERENCES human_waits (ticket_id, id),
            ADD CHECK (NOT advanced_wait OR (wait_id IS NOT NULL AND audience = 'public'));
        CREATE UNIQUE INDEX ticket_messages_advanced_wait ON ticket_messages (wait_id) WHERE advanced_wait;
        ALTER TABLE step_executions DROP CONSTRAINT step_executions_step_key_check,
            DROP CONSTRAINT step_executions_sequence_check, DROP CONSTRAINT step_executions_outcome_check,
            DROP CONSTRAINT step_executions_next_node_check,
            ADD CONSTRAINT step_executions_foundation_steps CHECK (
                (step_key = 'record_intake' AND sequence = 1 AND outcome = 'intake_recorded' AND next_node = 'confirm_intake')
                OR (step_key = 'resume_clarification' AND sequence = 2 AND outcome = 'manual_handoff' AND next_node = '__end__')
            );
        ALTER TABLE graph_checkpoints ADD COLUMN created_at timestamptz NOT NULL DEFAULT clock_timestamp();
        ALTER TABLE jobs ADD COLUMN attempt_started_at timestamptz;
        CREATE INDEX jobs_run_fence ON jobs (run_id, fence DESC);
        CREATE UNIQUE INDEX jobs_one_live_graph_job ON jobs (run_id)
            WHERE kind IN ('intake','continuation') AND state IN ('queued','running','retry_scheduled');
    """)


def downgrade():
    op.execute("""
        ALTER TABLE step_executions DROP CONSTRAINT step_executions_foundation_steps,
            ADD CHECK (step_key = 'record_intake'), ADD CHECK (sequence = 1),
            ADD CHECK (outcome = 'intake_recorded'), ADD CHECK (next_node = 'confirm_intake');
        DROP INDEX jobs_one_live_graph_job;
        DROP INDEX jobs_run_fence;
        ALTER TABLE jobs DROP COLUMN attempt_started_at;
        ALTER TABLE graph_checkpoints DROP COLUMN created_at;
        ALTER TABLE ticket_messages DROP COLUMN advanced_wait, DROP COLUMN wait_id;
        DROP TABLE human_waits;
        ALTER TABLE domain_events ALTER COLUMN actor_id SET NOT NULL;
        ALTER TABLE domain_events DROP CONSTRAINT domain_events_type_check;
        ALTER TABLE domain_events ADD CONSTRAINT domain_events_type_check CHECK (type IN (
            'submitted','message_added','assigned','triage_overridden','resolve','close','cancel','reopen'
        ));
    """)
