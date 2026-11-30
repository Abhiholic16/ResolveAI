"""Add versioned synthetic evidence and embedding storage."""

from alembic import op

revision = "0007_evidence"
down_revision = "0006_human_waits"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE evidence_documents (
            organization_id uuid NOT NULL REFERENCES organizations,
            source_id text NOT NULL,
            version integer NOT NULL CHECK (version > 0),
            kind text NOT NULL CHECK (kind IN ('kb', 'historical')),
            category text NOT NULL CHECK (category IN (
                'connectivity', 'identity_access', 'email_collaboration', 'software_apps', 'unknown'
            )),
            title text NOT NULL,
            queue_id uuid,
            policy text NOT NULL CHECK (policy IN ('self_help', 'staff_reference', 'blocked')),
            provenance text NOT NULL CHECK (provenance = 'reviewed-fictional'),
            content_hash text NOT NULL CHECK (length(content_hash) = 64),
            current boolean NOT NULL DEFAULT false,
            revoked_at timestamptz,
            PRIMARY KEY (organization_id, source_id, version),
            FOREIGN KEY (organization_id, queue_id) REFERENCES queues (organization_id, id),
            CHECK ((policy = 'self_help' AND kind = 'kb' AND queue_id IS NULL)
                OR (policy = 'staff_reference' AND queue_id IS NOT NULL)
                OR policy = 'blocked')
        );
        CREATE UNIQUE INDEX evidence_one_current_version
            ON evidence_documents (organization_id, source_id) WHERE current;

        CREATE TABLE evidence_chunks (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            source_id text NOT NULL,
            version integer NOT NULL,
            section_id text NOT NULL,
            title text NOT NULL,
            body text NOT NULL,
            payload jsonb NOT NULL DEFAULT '{}',
            exact_terms text[] NOT NULL,
            search_text tsvector GENERATED ALWAYS AS (
                setweight(to_tsvector('english', title), 'A') ||
                setweight(to_tsvector('english', body), 'B')
            ) STORED,
            content_hash text NOT NULL CHECK (length(content_hash) = 64),
            UNIQUE (organization_id, source_id, version, section_id),
            FOREIGN KEY (organization_id, source_id, version)
                REFERENCES evidence_documents (organization_id, source_id, version)
        );
        CREATE INDEX evidence_fts ON evidence_chunks USING gin (search_text);
        CREATE INDEX evidence_exact ON evidence_chunks USING gin (exact_terms);

        CREATE TABLE evidence_embeddings (
            chunk_id uuid NOT NULL REFERENCES evidence_chunks,
            model text NOT NULL,
            format text NOT NULL,
            dimensions integer NOT NULL CHECK (dimensions = 768),
            content_hash text NOT NULL CHECK (length(content_hash) = 64),
            embedding vector(768) NOT NULL CHECK (abs(vector_norm(embedding) - 1) < 0.0001),
            PRIMARY KEY (chunk_id, model, format, dimensions)
        );
    """)


def downgrade():
    op.execute("DROP TABLE evidence_embeddings, evidence_chunks, evidence_documents")
