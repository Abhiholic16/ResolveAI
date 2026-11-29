"""Persist foundation ticket intake and manual lifecycle."""

from alembic import op

revision = "0003_tickets"
down_revision = "0002_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE grants DROP CONSTRAINT grants_check1;
        ALTER TABLE grants ADD CONSTRAINT grants_capability_scope CHECK (
            (queue_id IS NULL AND capability IN ('operations.read', 'ticket.backlog')) OR
            (queue_id IS NOT NULL AND capability IN ('queue.read', 'approval.review', 'queue.assign'))
        );
        CREATE SEQUENCE ticket_reference_seq;
        CREATE TABLE routing_policies (
            version text PRIMARY KEY
        );
        INSERT INTO routing_policies VALUES ('1.3');
        CREATE TABLE tickets (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL REFERENCES organizations,
            requester_id uuid NOT NULL,
            reference text NOT NULL DEFAULT ('RA-' || nextval('ticket_reference_seq')),
            summary text NOT NULL,
            description text NOT NULL,
            reported_impact text NOT NULL CHECK (reported_impact IN ('broad','team','individual')),
            device_hint text, service_hint text,
            category text CHECK (category IN ('vpn_connectivity','identity_access','email_collaboration','software_apps','other_unknown')),
            verified_impact text CHECK (verified_impact IN ('broad','team','individual')),
            verified_urgency text CHECK (verified_urgency IN ('immediate','time_sensitive','routine')),
            effective_priority text CHECK (effective_priority IN ('p1','p2','p3','p4')),
            routing_policy_version text REFERENCES routing_policies,
            queue_id uuid, assignee_id uuid, predecessor_id uuid,
            urgent_review boolean NOT NULL DEFAULT false,
            status text NOT NULL DEFAULT 'submitted' CHECK (status IN (
                'submitted','in_progress','awaiting_employee','awaiting_approval','resolved','closed','cancelled'
            )),
            generation bigint NOT NULL DEFAULT 1 CHECK (generation > 0),
            row_version bigint NOT NULL DEFAULT 1 CHECK (row_version > 0),
            requested_disposition text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (organization_id, id), UNIQUE (organization_id, reference),
            FOREIGN KEY (organization_id, requester_id) REFERENCES users (organization_id, id),
            FOREIGN KEY (organization_id, queue_id) REFERENCES queues (organization_id, id),
            FOREIGN KEY (organization_id, assignee_id) REFERENCES users (organization_id, id),
            FOREIGN KEY (organization_id, predecessor_id) REFERENCES tickets (organization_id, id),
            CHECK (assignee_id IS NULL OR queue_id IS NOT NULL)
        );
        CREATE INDEX tickets_requester_history ON tickets (organization_id, requester_id, updated_at DESC, id DESC);
        CREATE INDEX tickets_queue_history ON tickets (organization_id, queue_id, updated_at DESC, id DESC);
        CREATE TABLE workflow_runs (
            id uuid PRIMARY KEY, organization_id uuid NOT NULL, ticket_id uuid NOT NULL,
            generation bigint NOT NULL, graph_version text NOT NULL,
            state text NOT NULL CHECK (state IN ('active','waiting_for_clarification','waiting_for_confirmation',
                'waiting_for_engineer_review','waiting_for_approval','completed','escalated','failed','cancelled',
                'needs_reconciliation')),
            terminal_reason text,
            active_ms bigint NOT NULL DEFAULT 0, node_visits integer NOT NULL DEFAULT 0,
            decision_calls integer NOT NULL DEFAULT 0, diagnostic_reads integer NOT NULL DEFAULT 0,
            mutations integer NOT NULL DEFAULT 0,
            UNIQUE (organization_id, ticket_id, id),
            FOREIGN KEY (organization_id, ticket_id) REFERENCES tickets (organization_id, id)
        );
        CREATE UNIQUE INDEX workflow_runs_active ON workflow_runs (ticket_id)
            WHERE state NOT IN ('completed','escalated','failed','cancelled');
        CREATE TABLE domain_events (
            id uuid PRIMARY KEY, organization_id uuid NOT NULL, ticket_id uuid NOT NULL,
            actor_id uuid NOT NULL, run_id uuid,
            type text NOT NULL CHECK (type IN ('submitted','message_added','assigned','triage_overridden','resolve','close','cancel','reopen')),
            from_status text, to_status text NOT NULL, row_version bigint NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (organization_id, ticket_id, id),
            FOREIGN KEY (organization_id, actor_id) REFERENCES users (organization_id, id),
            FOREIGN KEY (organization_id, ticket_id) REFERENCES tickets (organization_id, id),
            FOREIGN KEY (organization_id, ticket_id, run_id) REFERENCES workflow_runs (organization_id, ticket_id, id)
        );
        CREATE TABLE jobs (
            id uuid PRIMARY KEY, organization_id uuid NOT NULL, ticket_id uuid NOT NULL,
            event_id uuid NOT NULL, run_id uuid NOT NULL, kind text NOT NULL,
            available_at timestamptz NOT NULL DEFAULT now(),
            attempts integer NOT NULL DEFAULT 0, fence bigint NOT NULL DEFAULT 0,
            lease_owner text, lease_expires_at timestamptz,
            state text NOT NULL DEFAULT 'queued' CHECK (state IN (
                'queued','running','succeeded','failed','cancelled','retry_scheduled'
            )),
            UNIQUE (kind, event_id),
            FOREIGN KEY (organization_id, ticket_id, event_id) REFERENCES domain_events (organization_id, ticket_id, id),
            FOREIGN KEY (organization_id, ticket_id, run_id) REFERENCES workflow_runs (organization_id, ticket_id, id)
        );
        CREATE INDEX jobs_due ON jobs (available_at) WHERE state IN ('queued','retry_scheduled');
        CREATE INDEX jobs_expiring ON jobs (lease_expires_at) WHERE state = 'running';
        CREATE TABLE ticket_messages (
            id uuid PRIMARY KEY, organization_id uuid NOT NULL, ticket_id uuid NOT NULL,
            author_id uuid NOT NULL, audience text NOT NULL CHECK (audience IN ('public','internal')),
            type text NOT NULL DEFAULT 'ordinary', body text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (organization_id, ticket_id) REFERENCES tickets (organization_id, id),
            FOREIGN KEY (organization_id, author_id) REFERENCES users (organization_id, id)
        );
        CREATE INDEX ticket_messages_history ON ticket_messages (ticket_id, created_at DESC, id DESC);
        CREATE TABLE ticket_assignments (
            event_id uuid PRIMARY KEY REFERENCES domain_events,
            organization_id uuid NOT NULL, source_queue_id uuid, queue_id uuid NOT NULL, assignee_id uuid,
            FOREIGN KEY (organization_id, source_queue_id) REFERENCES queues (organization_id, id),
            FOREIGN KEY (organization_id, queue_id) REFERENCES queues (organization_id, id),
            FOREIGN KEY (organization_id, assignee_id) REFERENCES users (organization_id, id)
        );
        CREATE TABLE triage_decisions (
            event_id uuid PRIMARY KEY REFERENCES domain_events,
            routing_policy_version text NOT NULL REFERENCES routing_policies,
            category text NOT NULL, verified_impact text NOT NULL, verified_urgency text NOT NULL,
            effective_priority text NOT NULL, override boolean NOT NULL DEFAULT true
        );
        CREATE TABLE ticket_outcomes (
            event_id uuid PRIMARY KEY REFERENCES domain_events,
            outcome text NOT NULL, source text NOT NULL DEFAULT 'manual'
        );
        CREATE TABLE audit_events (
            id uuid PRIMARY KEY, organization_id uuid NOT NULL, ticket_id uuid NOT NULL,
            event_id uuid NOT NULL UNIQUE, correlation_id uuid NOT NULL,
            visibility text NOT NULL DEFAULT 'internal', reason text,
            resource_id uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (organization_id, ticket_id, event_id) REFERENCES domain_events (organization_id, ticket_id, id)
        );
        CREATE INDEX audit_ticket_history ON audit_events (organization_id, ticket_id, created_at DESC);
        CREATE TABLE request_idempotency (
            organization_id uuid NOT NULL, actor_id uuid NOT NULL, operation text NOT NULL,
            key text NOT NULL, digest text NOT NULL, ticket_id uuid NOT NULL, resource_id uuid NOT NULL,
            PRIMARY KEY (organization_id, actor_id, operation, key),
            FOREIGN KEY (organization_id, actor_id) REFERENCES users (organization_id, id),
            FOREIGN KEY (organization_id, ticket_id) REFERENCES tickets (organization_id, id)
        );
    """)


def downgrade() -> None:
    raise RuntimeError("Ticket history requires a forward migration.")
