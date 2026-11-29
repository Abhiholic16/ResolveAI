"""Opt-in tests against an isolated, newly created PostgreSQL database."""

import os
import secrets
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text

from app.auth import token_hash, verify_password
from app.database import make_engine
from app.main import create_app
from app.policy import Actor, Grant, Principal
from app.seed_demo import SLUG, fixture_id, seed
from app.settings import Settings

ORIGIN = "http://127.0.0.1:8080"
COOKIE = "resolveai_session"
SESSION = "/api/v1/session"
WORKSPACE = "/api/v1/workspace"


@pytest.fixture(scope="module")
def store():
    if os.getenv("RUN_POSTGRES_AUTH_TESTS") != "1":
        pytest.skip("Set RUN_POSTGRES_AUTH_TESTS=1 with a PostgreSQL test server.")
    settings = Settings()
    admin = make_engine(settings).execution_options(isolation_level="AUTOCOMMIT")
    database = "resolveai_test_" + uuid4().hex
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {database}"))
    password = secrets.token_urlsafe(24)
    try:
        with pytest.MonkeyPatch.context() as env:
            env.setenv("POSTGRES_DB", database)
            env.setenv("AUTH_ORIGIN", ORIGIN)
            env.setenv("AUTH_LOCAL_HTTP", "true")
            env.setenv("AUTH_ORGANIZATION", SLUG)
            env.setenv("DEMO_SEED_PASSWORD", password)
            config = Config("alembic.ini")
            command.upgrade(config, "0001_enable_vector")
            command.upgrade(config, "head")
            command.upgrade(config, "head")
            seed()
            yield Settings(), password
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE {database} WITH (FORCE)"))
        admin.dispose()


@pytest.fixture
def client(store):
    settings, password = store
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        with client.app.state.engine.begin() as conn:
            conn.execute(text("DELETE FROM login_limits"))
        yield client, password


def sign_in(client, login, password, origin=ORIGIN):
    return client.post(SESSION, json={"login": login, "password": password},
                       headers={"Origin": origin, "X-CSRF-Token": "login"})


def test_seed_database_and_passwords(client, monkeypatch):
    client, password = client
    engine = client.app.state.engine
    with engine.connect() as conn:
        hashes = conn.scalars(text("SELECT password_hash FROM users ORDER BY login")).all()
        assert len(hashes) == len(set(hashes)) == 4
        assert all(value.startswith("$argon2id$") and verify_password(value, password) for value in hashes)
        assert conn.scalar(text("SELECT count(*) FROM queues")) == 5
        assert conn.scalar(text("SELECT count(*) FROM grants")) == 5
    monkeypatch.setenv("DEMO_SEED_PASSWORD", secrets.token_urlsafe(24))
    seed()
    with engine.connect() as conn:
        assert conn.scalars(text("SELECT password_hash FROM users ORDER BY login")).all() == hashes
        assert conn.scalar(text("SELECT count(*) FROM grants")) == 5


def test_rotation_expiry_and_logout(client):
    client, password = client
    assert client.get(SESSION).status_code == 401
    first = sign_in(client, "employee", password)
    assert first.status_code == 200
    assert "HttpOnly" in first.headers["set-cookie"]
    assert "SameSite=lax" in first.headers["set-cookie"]
    assert "Secure" not in first.headers["set-cookie"]
    old = client.cookies[COOKIE]
    second = sign_in(client, "employee", password)
    token = client.cookies[COOKIE]
    assert old != token
    assert client.get(SESSION).json() == second.json()
    with client.app.state.engine.begin() as conn:
        stored = conn.execute(text("SELECT token_hash, revoked_at FROM sessions")).all()
        assert (token_hash(token), None) in stored
        assert any(digest == token_hash(old) and revoked for digest, revoked in stored)
        conn.execute(text("UPDATE sessions SET expires_at = now() WHERE token_hash = :digest"),
                     {"digest": token_hash(token)})
    assert client.get(SESSION).status_code == 401
    third = sign_in(client, "employee", password)
    token = client.cookies[COOKIE]
    headers = {"Origin": ORIGIN, "X-CSRF-Token": third.json()["csrf_token"]}
    assert client.delete(SESSION, headers=headers).status_code == 204
    client.cookies.set(COOKIE, token)
    assert client.get(SESSION).status_code == 401


def test_csrf_safe_errors_and_throttling(client):
    client, password = client
    bad = {"login": "employee", "password": password}
    assert client.post(SESSION, json=bad, headers={"Origin": ORIGIN}).status_code == 403
    assert sign_in(client, "employee", password, "https://other.invalid").status_code == 403
    invalid = client.post(SESSION, json={"password": password},
                          headers={"Origin": ORIGIN, "X-CSRF-Token": "login"})
    assert invalid.status_code == 422
    assert set(invalid.json()) == {"code", "message", "request_id"}
    assert password not in invalid.text
    unknown = sign_in(client, "unknown", password)
    for _ in range(5):
        denied = sign_in(client, "employee", secrets.token_urlsafe(24))
        assert denied.status_code == unknown.status_code == 401
        assert denied.json()["message"] == unknown.json()["message"]
    assert sign_in(client, "employee", password).status_code == 429
    with client.app.state.engine.begin() as conn:
        conn.execute(text("UPDATE login_limits SET window_start = now() - interval '6 minutes'"))
    session = sign_in(client, "employee", password)
    assert session.status_code == 200
    csrf = session.json()["csrf_token"]
    assert client.delete(SESSION, headers={"Origin": ORIGIN}).status_code == 403
    assert client.delete(SESSION, headers={"Origin": ORIGIN, "X-CSRF-Token": "wrong"}).status_code == 403
    assert client.delete(SESSION, headers={"X-CSRF-Token": csrf}).status_code == 403
    assert client.get(SESSION).status_code == 200


def test_workspace_direct_scope_and_live_changes(client):
    client, password = client
    identity = f"{WORKSPACE}/queues/{fixture_id('Identity')}"
    connectivity = f"{WORKSPACE}/queues/{fixture_id('Connectivity')}"
    foreign_org, foreign_queue = uuid4(), uuid4()
    with client.app.state.engine.begin() as conn:
        conn.execute(text("INSERT INTO organizations VALUES (:org, :slug, 'Other fixture')"),
                     {"org": foreign_org, "slug": str(foreign_org)})
        conn.execute(text("INSERT INTO queues VALUES (:queue, :org, 'identity', 'Other fixture queue')"),
                     {"org": foreign_org, "queue": foreign_queue})
    for route in (identity, f"{WORKSPACE}/queues", f"{WORKSPACE}/approvals", f"{WORKSPACE}/operations"):
        assert client.get(route).status_code == 401
    assert sign_in(client, "employee", password).status_code == 200
    assert client.get(identity).status_code == 404
    assert client.get(f"{WORKSPACE}/queues").status_code == 403
    assert client.get(f"{WORKSPACE}/operations").status_code == 403
    assert sign_in(client, "engineer", password).status_code == 200
    assert client.get(identity).status_code == 200
    assert client.get(connectivity).status_code == 404
    assert client.get(f"{WORKSPACE}/queues/{foreign_queue}").status_code == 404
    assert client.get(f"{WORKSPACE}/approvals").status_code == 403
    assert sign_in(client, "approver", password).status_code == 200
    assert [g["queue_name"] for g in client.get(f"{WORKSPACE}/approvals").json()] == ["Identity"]
    with client.app.state.engine.begin() as conn:
        conn.execute(text("UPDATE grants SET revoked_at = now() WHERE capability = 'approval.review'"))
    try:
        assert client.get(f"{WORKSPACE}/approvals").status_code == 403
        assert all(g["capability"] != "approval.review" for g in client.get(SESSION).json()["grants"])
    finally:
        with client.app.state.engine.begin() as conn:
            conn.execute(text("UPDATE grants SET revoked_at = NULL WHERE capability = 'approval.review'"))
    assert sign_in(client, "admin", password).status_code == 200
    assert client.get(f"{WORKSPACE}/operations").status_code == 200
    assert client.get(f"{WORKSPACE}/approvals").status_code == 403
    assert client.get(identity).status_code == 404


def test_ticket_visibility_policy():
    org, other_org, owner, other_user, queue = [uuid4() for _ in range(5)]
    employee = Principal(actor=Actor(id=owner, organization_id=org, display_name="Fixture", role="employee"), grants=[])
    engineer = Principal(
        actor=Actor(id=other_user, organization_id=org, display_name="Fixture", role="engineer"),
        grants=[Grant(capability="queue.read", queue_id=queue, queue_name="Fixture")],
    )
    assert employee.can_read_ticket(org, owner, None)
    assert not employee.can_read_ticket(org, other_user, queue)
    assert not employee.can_read_ticket(other_org, owner, queue)
    assert engineer.can_read_ticket(org, owner, queue)
    assert not engineer.can_read_ticket(org, owner, None)
    assert not engineer.can_read_ticket(other_org, owner, queue)


def test_https_cookie_flag(client, store):
    _, password = client
    settings, _ = store
    origin = "https://workspace.example.invalid"
    hosted = settings.model_copy(update={"auth_origin": origin, "auth_local_http": False})
    with TestClient(create_app(hosted), base_url=origin) as secure:
        response = sign_in(secure, "admin", password, origin)
        assert response.status_code == 200
        assert "Secure" in response.headers["set-cookie"]
        assert secure.get(SESSION).status_code == 200
