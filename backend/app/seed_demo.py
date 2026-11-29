"""Explicit, local-only, additive synthetic fixture command."""

import os
from uuid import UUID, uuid5

from sqlalchemy import text

from app.auth import passwords
from app.database import make_engine
from app.settings import Settings

NAMESPACE = UUID("53b7c694-89ae-4003-ad87-aa0923fb1868")
SLUG = "resolveai-demo"
QUEUES = ("Manual Triage", "Identity", "Connectivity", "Collaboration", "Applications")
USERS = (
    ("employee", "Morgan Lee", "employee", ()),
    ("engineer", "Jamie Rivera", "engineer", (("queue.read", "Manual Triage"), ("queue.read", "Identity"), ("ticket.backlog", None), ("queue.assign", "Manual Triage"), ("queue.assign", "Identity"))),
    ("approver", "Taylor Kim", "engineer", (("queue.read", "Identity"), ("approval.review", "Identity"))),
    ("admin", "Alex Patel", "admin", (("operations.read", None),)),
)


def fixture_id(key: str) -> UUID:
    return uuid5(NAMESPACE, key)


def seed() -> None:
    settings = Settings()
    if not settings.auth_local_http or settings.auth_organization != SLUG:
        raise SystemExit("Demo seed requires local HTTP mode and the synthetic organization.")
    password = os.environ.get("DEMO_SEED_PASSWORD", "")
    if not 16 <= len(password) <= 256:
        raise SystemExit("Pass a local demo password of 16 to 256 characters.")
    engine = make_engine(settings)
    org = fixture_id(SLUG)
    try:
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO organizations VALUES (:id, :slug, 'ResolveAI Demo')
                ON CONFLICT (slug) DO NOTHING
            """), {"id": org, "slug": SLUG})
            stored_org = conn.scalar(text("SELECT id FROM organizations WHERE slug = :slug"), {"slug": SLUG})
            if stored_org != org:
                raise SystemExit("The demo organization slug belongs to an existing organization.")
            queue_ids = {}
            for name in QUEUES:
                slug = name.lower().replace(" ", "-")
                conn.execute(text("""
                    INSERT INTO queues VALUES (:id, :org, :slug, :name)
                    ON CONFLICT (organization_id, slug) DO NOTHING
                """), {"id": fixture_id(name), "org": org, "slug": slug, "name": name})
                queue_ids[name] = conn.scalar(text("""
                    SELECT id FROM queues WHERE organization_id = :org AND slug = :slug
                """), {"org": org, "slug": slug})
            for login, name, role, grants in USERS:
                user = conn.execute(text("""
                    INSERT INTO users (id, organization_id, login, display_name, password_hash, role)
                    VALUES (:id, :org, :login, :name, :credential, :role)
                    ON CONFLICT (organization_id, login) DO NOTHING RETURNING id
                """), {"id": fixture_id(login), "org": org, "login": login, "name": name,
                       "credential": passwords.hash(password), "role": role}).scalar()
                if user is None:
                    user = conn.scalar(text('SELECT id FROM users WHERE organization_id = :org AND login = :login'),
                                       {'org': org, 'login': login})
                    if user != fixture_id(login):
                        continue
                    grants = tuple(grant for grant in grants if grant[0] in ('ticket.backlog', 'queue.assign'))
                for capability, queue in grants:
                    conn.execute(text("""
                        INSERT INTO grants (organization_id, user_id, queue_id, capability)
                        VALUES (:org, :user, :queue, :capability) ON CONFLICT DO NOTHING
                    """), {"org": org, "user": user, "queue": queue_ids[queue] if queue else None,
                           "capability": capability})
    finally:
        engine.dispose()
    print("Synthetic demo seed complete. Existing identities and grants were preserved.")


if __name__ == "__main__":
    seed()
