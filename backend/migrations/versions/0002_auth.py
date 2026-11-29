"""Add organizations, identities, scoped grants and sessions."""

from alembic import op

revision = "0002_auth"
down_revision = "0001_enable_vector"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE organizations (
            id uuid PRIMARY KEY, slug text NOT NULL UNIQUE, name text NOT NULL
        );
        CREATE TABLE users (
            id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations,
            login text NOT NULL, display_name text NOT NULL, password_hash text NOT NULL,
            role text NOT NULL CHECK (role IN ('employee', 'engineer', 'admin')),
            active boolean NOT NULL DEFAULT true,
            UNIQUE (organization_id, login), UNIQUE (organization_id, id),
            CHECK (login = lower(btrim(login)))
        );
        CREATE TABLE queues (
            id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations,
            slug text NOT NULL, name text NOT NULL,
            UNIQUE (organization_id, slug), UNIQUE (organization_id, id)
        );
        CREATE TABLE grants (
            organization_id uuid NOT NULL, user_id uuid NOT NULL, queue_id uuid,
            capability text NOT NULL,
            valid_from timestamptz NOT NULL DEFAULT now(), expires_at timestamptz,
            revoked_at timestamptz,
            FOREIGN KEY (organization_id, user_id) REFERENCES users (organization_id, id),
            FOREIGN KEY (organization_id, queue_id) REFERENCES queues (organization_id, id),
            UNIQUE NULLS NOT DISTINCT (user_id, capability, queue_id),
            CHECK (expires_at IS NULL OR expires_at > valid_from),
            CHECK ((queue_id IS NULL AND capability = 'operations.read') OR
                   (queue_id IS NOT NULL AND capability IN ('queue.read', 'approval.review')))
        );
        CREATE TABLE sessions (
            token_hash bytea PRIMARY KEY CHECK (octet_length(token_hash) = 32),
            user_id uuid NOT NULL REFERENCES users,
            expires_at timestamptz NOT NULL, revoked_at timestamptz
        );
        CREATE INDEX sessions_expiry ON sessions (expires_at);
        CREATE TABLE login_limits (
            bucket bytea PRIMARY KEY, window_start timestamptz NOT NULL,
            attempts integer NOT NULL CHECK (attempts > 0)
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE login_limits, sessions, grants, queues, users, organizations")
