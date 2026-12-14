"""Durable ticket learning and reviewed publication."""
from alembic import op

revision = "0011_knowledge_lifecycle"
down_revision = "0010_clarification_rounds"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE grants DROP CONSTRAINT grants_capability_scope;
        ALTER TABLE grants ADD CONSTRAINT grants_capability_scope CHECK (
            (queue_id IS NULL AND capability IN ('operations.read', 'ticket.backlog', 'knowledge.review')) OR
            (queue_id IS NOT NULL AND capability IN ('queue.read', 'approval.review', 'queue.assign'))
        );
        ALTER TABLE evidence_documents DROP CONSTRAINT evidence_documents_provenance_check;
        ALTER TABLE evidence_documents ADD CONSTRAINT evidence_documents_provenance_check
            CHECK (provenance IN ('reviewed-fictional', 'ticket-history', 'reviewed-article'));
        CREATE TABLE knowledge_cases (
            event_id uuid PRIMARY KEY REFERENCES ticket_outcomes(event_id),
            organization_id uuid NOT NULL REFERENCES organizations,
            ticket_id uuid NOT NULL,
            queue_id uuid NOT NULL,
            outcome text NOT NULL DEFAULT 'unconfirmed'
                CHECK (outcome IN ('unconfirmed','confirmed','unsuccessful','reopened')),
            confirmed_at timestamptz,
            verified_root_cause text,
            indexed_at timestamptz,
            proposal_completed boolean NOT NULL DEFAULT false,
            due_at timestamptz NOT NULL DEFAULT now(),
            lease uuid,
            FOREIGN KEY (organization_id,ticket_id) REFERENCES tickets(organization_id,id),
            FOREIGN KEY (organization_id,queue_id) REFERENCES queues(organization_id,id)
        );
        CREATE INDEX knowledge_cases_ticket ON knowledge_cases(ticket_id);
        CREATE TABLE knowledge_drafts (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL REFERENCES organizations,
            case_event uuid UNIQUE REFERENCES knowledge_cases,
            source_id text NOT NULL,
            base_version integer,
            version integer,
            document jsonb NOT NULL,
            status text NOT NULL DEFAULT 'draft' CHECK
                (status IN ('draft','associated','rejected','indexing','published','superseded','withdrawn')),
            revision integer NOT NULL DEFAULT 1,
            created_at timestamptz NOT NULL DEFAULT now(),
            due_at timestamptz NOT NULL DEFAULT now(),
            lease uuid
        );
        CREATE UNIQUE INDEX knowledge_one_pending_source ON knowledge_drafts(organization_id,source_id)
            WHERE status='indexing';
        CREATE TABLE knowledge_audit (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            organization_id uuid NOT NULL REFERENCES organizations,
            draft_id uuid NOT NULL REFERENCES knowledge_drafts,
            actor_id uuid,
            action text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
    """)


def downgrade():
    raise RuntimeError("Restore from backup to preserve knowledge lifecycle records")
