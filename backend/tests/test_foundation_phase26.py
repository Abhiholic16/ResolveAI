"""Foundation restart and current-grant verification on PostgreSQL."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import create_app
from app.seed_demo import fixture_id
from test_auth import ORIGIN, client, store  # noqa: F401
from test_tickets import TICKETS, create, login, post


def test_intake_replays_after_restart_with_unreachable_provider(client, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_URL", "http://127.0.0.1:1")
    http, password = client
    key = uuid4().hex
    headers = login(http, "employee", password)
    first = create(http, headers, key)
    assert first.status_code == 201
    ticket = first.json()["id"]
    with TestClient(create_app(http.app.state.settings), base_url=ORIGIN) as restarted:
        headers = login(restarted, "employee", password)
        replay = create(restarted, headers, key)
        assert replay.status_code == 201 and replay.json()["id"] == ticket
        assert restarted.get(TICKETS + "/" + ticket).status_code == 200
        with restarted.app.state.engine.connect() as db:
            assert db.scalar(text("SELECT count(*) FROM jobs WHERE ticket_id = :id"), {"id": ticket}) == 1


def test_run_and_audit_direct_scope_and_live_revocation(client):
    http, password = client
    engine = http.app.state.engine
    employee = login(http, "employee", password)
    ticket = create(http, employee).json()["id"]
    with engine.begin() as db:
        run = db.scalar(text("SELECT id FROM workflow_runs WHERE ticket_id = :ticket"), {"ticket": ticket})
    run_path = f"{TICKETS}/{ticket}/runs/{run}"
    audit_path = f"/api/v1/operations/audit?ticket_id={ticket}&limit=1"
    assert http.get(run_path).status_code == 404
    assert http.get(audit_path).status_code == 403

    engineer = login(http, "engineer", password)
    assert http.get(run_path).status_code == 200
    assert http.get(f"{TICKETS}/{ticket}/runs/{uuid4()}").status_code == 404
    assigned = post(http, f"/{ticket}/assign", {
        "expected_version": 1, "queue_id": str(fixture_id("Identity")), "reason": "Synthetic scope",
    }, engineer)
    assert assigned.status_code == 200
    assert http.get(run_path).status_code == 200
    with engine.begin() as db:
        db.execute(text("""
            UPDATE grants SET revoked_at = clock_timestamp()
            WHERE user_id = :engineer AND queue_id = :queue AND capability = 'queue.read'
        """), {"engineer": fixture_id("engineer"), "queue": fixture_id("Identity")})
    assert http.get(run_path).status_code == 404
    assert http.get(audit_path).status_code == 403

    login(http, "admin", password)
    first = http.get(audit_path)
    assert first.status_code == 200, first.text
    assert first.json()["items"][0]["type"] == "assigned"
    older = http.get(audit_path + "&cursor=" + first.json()["next_cursor"])
    assert older.status_code == 200, older.text
    assert older.json()["items"][0]["type"] == "submitted"
    with engine.begin() as db:
        db.execute(text("""
            UPDATE grants SET revoked_at = clock_timestamp()
            WHERE user_id = :admin AND capability = 'operations.read'
        """), {"admin": fixture_id("admin")})
    assert http.get(audit_path).status_code == 403
