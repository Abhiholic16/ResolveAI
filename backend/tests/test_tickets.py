"""Foundation intake and lifecycle tests on real PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.seed_demo import fixture_id
from test_auth import ORIGIN, client, sign_in, store  # noqa: F401

TICKETS = "/api/v1/tickets"


def login(test_client, name, password):
    response = sign_in(test_client, name, password)
    assert response.status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


def post(test_client, path, payload, headers, key=None):
    return test_client.post(TICKETS + path, headers={**headers, "Idempotency-Key": key or uuid4().hex}, json=payload)


def create(test_client, headers, key=None):
    return post(test_client, "", {"summary": "Synthetic VPN issue", "description": "Disconnects",
                                  "reported_impact": "team", "device_hint": "untrusted hint"}, headers, key)


def test_intake_persists_one_complete_unit_without_provider(client):
    http, password = client
    auth = login(http, "employee", password)
    key = uuid4().hex
    response = create(http, auth, key)
    assert response.status_code == 201, response.text
    ticket = response.json()
    assert ticket["status"] == "submitted" and ticket["row_version"] == 1
    assert "queue_id" not in ticket and "verified_impact" not in ticket
    assert create(http, auth, key).json()["id"] == ticket["id"]
    assert post(http, "", {"summary": "changed", "description": "anything", "reported_impact": "team"},
                auth, key).status_code == 409
    with http.app.state.engine.connect() as db:
        row = db.execute(text("""SELECT * FROM tickets WHERE id = :id"""), ticket).mappings().one()
        assert row["reported_impact"] == "team"
        for field in ("category", "verified_impact", "verified_urgency", "effective_priority",
                      "routing_policy_version", "queue_id", "assignee_id"):
            assert row[field] is None
        assert not row["urgent_review"]
        for table in ("domain_events", "audit_events", "workflow_runs", "jobs", "request_idempotency"):
            assert db.scalar(text(f"SELECT count(*) FROM {table} WHERE ticket_id = :id"), ticket) == 1
        assert db.scalar(text("SELECT state FROM jobs WHERE ticket_id = :id"), ticket) == "queued"


def test_intake_rolls_back_if_job_cannot_persist(client):
    http, password = client
    auth = login(http, "employee", password)
    marker = uuid4().hex
    engine = http.app.state.engine
    with engine.begin() as db:
        db.execute(text("ALTER TABLE jobs ADD CONSTRAINT test_failure CHECK (kind <> 'intake') NOT VALID"))
    try:
        response = post(http, "", {"summary": marker, "description": "Synthetic failure",
                                    "reported_impact": "team"}, auth)
        assert response.status_code == 503
        with engine.connect() as db:
            assert not db.scalar(text("SELECT 1 FROM tickets WHERE summary = :marker"), {"marker": marker})
    finally:
        with engine.begin() as db:
            db.execute(text("ALTER TABLE jobs DROP CONSTRAINT test_failure"))


@pytest.mark.parametrize("impact,urgency,priority", [
    ("broad", "immediate", "p1"), ("broad", "time_sensitive", "p2"), ("broad", "routine", "p3"),
    ("team", "immediate", "p2"), ("team", "time_sensitive", "p3"), ("team", "routine", "p4"),
    ("individual", "immediate", "p3"), ("individual", "time_sensitive", "p4"), ("individual", "routine", "p4"),
])
def test_scoped_manual_matrix_and_staff_note(client, impact, urgency, priority):
    http, password = client
    employee = login(http, "employee", password)
    created = create(http, employee).json()
    path = "/" + created["id"]
    cmd = {"expected_version": 1, "queue_id": str(fixture_id("Manual Triage")),
           "assignee_id": str(fixture_id("engineer")), "reason": "Synthetic claim"}
    approver = login(http, "approver", password)
    assert http.get(TICKETS + path).status_code == 404
    assert post(http, path + "/assign", cmd, approver).status_code == 404
    staff = login(http, "engineer", password)
    assert any(row["id"] == created["id"] for row in http.get(TICKETS).json()["items"])
    assigned = post(http, path + "/assign", cmd, staff)
    assert assigned.status_code == 200, assigned.text
    triage = {"expected_version": 2, "category": "vpn_connectivity", "verified_impact": impact,
              "verified_urgency": urgency, "effective_priority": priority, "reason": "Verified synthetic facts"}
    assert post(http, path + "/triage-override", {**triage, "effective_priority": "p2" if priority == "p1" else "p1"}, staff).status_code == 422
    actual = post(http, path + "/triage-override", triage, staff)
    assert actual.status_code == 200 and actual.json()["effective_priority"] == priority
    assert post(http, path + "/triage-override", triage, staff).status_code == 409
    assert post(http, path + "/messages", {"body": "Synthetic internal note", "audience": "internal"}, staff).status_code == 201
    employee = login(http, "employee", password)
    assert http.get(TICKETS + path + "/messages").json()["items"] == []
    assert post(http, path + "/messages", {"body": "Follow up", "audience": "public"}, employee).status_code == 201
    assert post(http, path + "/messages", {"body": "Denied", "audience": "internal"}, employee).status_code == 403


def test_concurrent_lifecycle_versions_and_replay(client):
    http, password = client
    employee = login(http, "employee", password)
    identifier = create(http, employee).json()["id"]
    path = "/" + identifier
    staff = login(http, "engineer", password)
    assert post(http, path + "/assign", {"queue_id": str(fixture_id("Identity")),
                "reason": "Missing precondition"}, staff).status_code == 428
    assert post(http, path + "/transitions", {"action": "close", "expected_version": 1,
                "reason": "Out of order"}, staff).status_code == 409
    assert post(http, path + "/assign", {"queue_id": str(fixture_id("Identity")), "expected_version": 1,
                "reason": "Synthetic claim"}, staff).status_code == 200
    resolution = {"action": "resolve", "expected_version": 2, "reason": "Staff verified",
                  "outcome": "Resolved by synthetic support"}
    keys = [uuid4().hex, uuid4().hex]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda key: post(http, path + "/transitions", resolution, staff, key), keys))
    assert sorted(response.status_code for response in results) == [200, 409]
    winner = next(key for key, response in zip(keys, results) if response.status_code == 200)
    assert post(http, path + "/transitions", resolution, staff, winner).status_code == 200
    assert post(http, path + "/transitions", {"action": "close", "expected_version": 3,
                "reason": "Resolution complete"}, staff).json()["status"] == "closed"
    employee = login(http, "employee", password)
    assert post(http, path + "/transitions", {"action": "reopen", "expected_version": 4,
                "reason": "Issue returned"}, employee).json()["status"] == "in_progress"
    with http.app.state.engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM audit_events WHERE ticket_id = :id"), {"id": identifier}) == 5
        assert db.scalar(text("SELECT count(*) FROM ticket_outcomes o JOIN domain_events e ON e.id = o.event_id "
                              "WHERE e.ticket_id = :id"), {"id": identifier}) == 1
        assert db.scalar(text("SELECT state FROM jobs WHERE ticket_id = :id"), {"id": identifier}) == "cancelled"



def test_live_backlog_revocation_and_other_employee_scope(client):
    http, password = client
    employee = login(http, "employee", password)
    identifier = create(http, employee).json()["id"]
    path = "/" + identifier
    engine = http.app.state.engine
    with engine.begin() as db:
        db.execute(text("""INSERT INTO users (id, organization_id, login, display_name, password_hash, role)
            SELECT :id, organization_id, 'other', 'Synthetic Other', password_hash, role
            FROM users WHERE login = 'employee'"""), {"id": uuid4()})
    other = login(http, "other", password)
    assert http.get(TICKETS).json()["items"] == []
    assert http.get(TICKETS + path).status_code == 404
    assert http.get(TICKETS + path + "/messages").status_code == 404
    assert post(http, path + "/messages", {"body": "Denied", "audience": "public"}, other).status_code == 404
    staff = login(http, "engineer", password)
    assert http.get(TICKETS + path).status_code == 200
    with engine.begin() as db:
        db.execute(text("UPDATE grants SET revoked_at = now() WHERE capability = 'ticket.backlog'"))
    assert http.get(TICKETS + path).status_code == 404
    assert not any(row["id"] == identifier for row in http.get(TICKETS).json()["items"])
    assert post(http, path + "/assign", {"queue_id": str(fixture_id("Manual Triage")), "expected_version": 1,
                "reason": "Scope revoked"}, staff).status_code == 404
    with engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM audit_events WHERE ticket_id = :id"), {"id": identifier}) == 1


def test_transfer_changes_visibility_and_owner_can_cancel(client):
    http, password = client
    employee = login(http, "employee", password)
    identifier = create(http, employee).json()["id"]
    path = "/" + identifier
    staff = login(http, "engineer", password)
    # Backlog revocation is exercised in a separate case using the same fixture store.
    with http.app.state.engine.begin() as db:
        db.execute(text("UPDATE grants SET revoked_at = NULL WHERE capability = 'ticket.backlog'"))
    first = {"queue_id": str(fixture_id("Manual Triage")), "expected_version": 1,
             "reason": "Claim for investigation"}
    assert post(http, path + "/assign", first, staff).status_code == 200
    assert post(http, path + "/assign", {**first, "expected_version": 2,
                "queue_id": str(fixture_id("Connectivity"))}, staff).status_code == 403
    approver = login(http, "approver", password)
    assert http.get(TICKETS + path).status_code == 404
    staff = login(http, "engineer", password)
    assert post(http, path + "/assign", {**first, "expected_version": 2,
                "queue_id": str(fixture_id("Identity")), "assignee_id": str(fixture_id("employee"))}, staff).status_code == 422
    transferred = post(http, path + "/assign", {**first, "expected_version": 2,
                       "queue_id": str(fixture_id("Identity")), "assignee_id": str(fixture_id("approver"))}, staff)
    assert transferred.status_code == 200
    approver = login(http, "approver", password)
    assert http.get(TICKETS + path).status_code == 200
    employee = login(http, "employee", password)
    cancelled = post(http, path + "/transitions", {"action": "cancel", "expected_version": 3,
                     "reason": "Requester withdrew the issue"}, employee)
    assert cancelled.json()["status"] == "cancelled"
    assert post(http, path + "/transitions", {"action": "reopen", "expected_version": 4,
                "reason": "Cancelled tickets stay terminal"}, employee).status_code == 409
    with http.app.state.engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM ticket_assignments a JOIN domain_events e ON e.id=a.event_id "
                              "WHERE e.ticket_id = :id"), {"id": identifier}) == 2


def test_cross_tenant_session_cannot_read_or_write_ticket(client):
    from app.auth import rotate

    http, password = client
    employee = login(http, "employee", password)
    identifier = create(http, employee).json()["id"]
    path = "/" + identifier
    other_org, other_user = uuid4(), uuid4()
    with http.app.state.engine.begin() as db:
        db.execute(text("INSERT INTO organizations (id, slug, name) VALUES (:id, :slug, 'Synthetic Tenant')"),
                   {"id": other_org, "slug": other_org.hex})
        db.execute(text("""INSERT INTO users (id, organization_id, login, display_name, password_hash, role)
            SELECT :id, :org, 'employee', 'Synthetic Tenant Employee', password_hash, role FROM users
            WHERE id = :source"""), {"id": other_user, "org": other_org, "source": fixture_id("employee")})
        token = rotate(db, other_user, None)
    http.cookies.clear()
    http.cookies.set("resolveai_session", token)
    session = http.get("/api/v1/session")
    assert session.status_code == 200
    auth = {"Origin": ORIGIN, "X-CSRF-Token": session.json()["csrf_token"]}
    assert http.get(TICKETS).json()["items"] == []
    assert http.get(TICKETS + path).status_code == 404
    assert post(http, path + "/transitions", {"action": "cancel", "expected_version": 1,
                "reason": "Cross-tenant command"}, auth).status_code == 404
    with http.app.state.engine.connect() as db:
        assert db.scalar(text("SELECT status FROM tickets WHERE id = :id"), {"id": identifier}) == "submitted"

def test_direct_evidence_rechecks_ticket_audience_and_version(client):
    from app.evidence_ingest import EvidenceDocument, ingest
    from app.seed_demo import SLUG

    http, password = client
    employee = login(http, "employee", password)
    path = "/" + create(http, employee).json()["id"]
    common = {
        "version": 1, "category": "identity_access", "kind": "kb",
        "provenance": "reviewed-fictional",
        "sections": [{"id": "scope", "heading": "Scope", "paragraphs": ["Fictional scope check."]}],
    }
    documents = [
        EvidenceDocument.model_validate(common | {
            "source_id": "direct-public", "title": "Employee guide", "policy": "self_help",
        }),
        EvidenceDocument.model_validate(common | {
            "source_id": "direct-staff", "title": "Restricted guide",
            "policy": "staff_reference", "queue": "identity",
        }),
    ]
    with http.app.state.engine.begin() as db:
        assert ingest(db, SLUG, documents) == 2
        chunks = dict(db.execute(text("""
            SELECT source_id, id FROM evidence_chunks WHERE source_id IN ('direct-public', 'direct-staff')
        """)).all())
    public = TICKETS + path + f"/evidence/direct-public/1/{chunks['direct-public']}"
    staff = TICKETS + path + f"/evidence/direct-staff/1/{chunks['direct-staff']}"
    assert http.get(public).json()["body"] == "Fictional scope check."
    assert http.get(public.replace("/1/", "/2/")).status_code == 404
    assert http.get(staff).status_code == 404

    engineer = login(http, "engineer", password)
    assert http.get(staff).status_code == 404
    for version, queue in enumerate(("Manual Triage", "Identity"), 1):
        assigned = post(http, path + "/assign", {
            "queue_id": str(fixture_id(queue)), "expected_version": version, "reason": "Scope regression",
        }, engineer)
        assert assigned.status_code == 200, assigned.text
        assert http.get(staff).status_code == (404 if version == 1 else 200)
    with http.app.state.engine.begin() as db:
        db.execute(text("UPDATE evidence_documents SET revoked_at=now() WHERE source_id='direct-staff'"))
    assert http.get(staff).status_code == 404

    login(http, "approver", password)
    assert http.get(public).status_code == 404
    login(http, "employee", password)
    with http.app.state.engine.begin() as db:
        assert ingest(db, SLUG, [documents[0].model_copy(update={"version": 2})]) == 1
    assert http.get(public).status_code == 404
