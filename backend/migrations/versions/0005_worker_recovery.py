"""Persist deterministic workflow steps and fenced graph projections."""

from alembic import op

revision = "0005_worker_recovery"
down_revision = "0004_ticket_history_guards"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE step_executions (
            run_id uuid NOT NULL REFERENCES workflow_runs(id),
            step_key text NOT NULL CHECK (step_key = 'record_intake'),
            sequence bigint NOT NULL CHECK (sequence = 1),
            outcome text NOT NULL CHECK (outcome = 'intake_recorded'),
            next_node text NOT NULL CHECK (next_node = 'confirm_intake'),
            committed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (run_id, step_key),
            UNIQUE (run_id, sequence)
        );
        CREATE TABLE graph_checkpoints (
            run_id uuid NOT NULL REFERENCES workflow_runs(id),
            namespace text NOT NULL,
            checkpoint_id text NOT NULL,
            parent_id text,
            fence bigint NOT NULL,
            schema_version integer NOT NULL,
            watermark bigint NOT NULL CHECK (watermark BETWEEN 0 AND 1),
            format text NOT NULL,
            payload bytea NOT NULL,
            PRIMARY KEY (run_id, namespace, checkpoint_id)
        );
        CREATE INDEX graph_checkpoints_attempt
            ON graph_checkpoints (run_id, namespace, fence, checkpoint_id DESC);
        CREATE TABLE graph_pending_writes (
            run_id uuid NOT NULL REFERENCES workflow_runs(id),
            namespace text NOT NULL,
            checkpoint_id text NOT NULL,
            fence bigint NOT NULL,
            task_id text NOT NULL,
            task_path text NOT NULL,
            write_index integer NOT NULL,
            channel text NOT NULL,
            format text NOT NULL,
            payload bytea NOT NULL,
            PRIMARY KEY (run_id, namespace, checkpoint_id, fence, task_id, write_index)
        );
        ALTER TABLE jobs ADD COLUMN last_error text;
        CREATE TABLE worker_heartbeats (
            worker_id text PRIMARY KEY,
            last_seen_at timestamptz NOT NULL
        );
    """)


def downgrade():
    op.execute("""
        DROP TABLE worker_heartbeats;
        ALTER TABLE jobs DROP COLUMN last_error;
        DROP TABLE graph_pending_writes;
        DROP TABLE graph_checkpoints;
        DROP TABLE step_executions;
    """)
