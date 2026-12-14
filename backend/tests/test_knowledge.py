"""Knowledge lifecycle regressions against disposable PostgreSQL."""
from sqlalchemy import text

from app.ai_provider import ProviderError
from app.evidence import EvidenceScope, search
from app.knowledge_worker import Proposal, process_knowledge
from app.seed_demo import fixture_id
from test_auth import client, store  # noqa: F401
from test_tickets import TICKETS, login, post

KNOWLEDGE = "/api/v1/knowledge"
MODEL = "gemini-embedding-2"


class Embedding:
    def __init__(self, broken=False):
        self.broken = broken

    def embed(self, data, deadline, *, title=None):
        if self.broken:
            raise ProviderError("unavailable")
        return [1.0] + [0.0] * 767

    def structured(self, *_):
        return Proposal(action="none", title="", category="unknown", paragraphs=[])


def grant(engine):
    with engine.begin() as db:
        db.execute(text("""INSERT INTO grants(organization_id,user_id,capability)
            SELECT organization_id,id,'knowledge.review' FROM users WHERE id=:id
            ON CONFLICT DO NOTHING"""), {"id": fixture_id("engineer")})


def test_approval_retry_and_withdrawal(client):
    http, password = client
    engine = http.app.state.engine
    grant(engine)
    login(http, "approver", password)
    assert http.get(KNOWLEDGE).status_code == 403
    headers = login(http, "engineer", password)
    draft = http.post(KNOWLEDGE, headers=headers, json={
        "title": "Synthetic knowledge version",
        "category": "connectivity",
        "sections": [{"id": "guidance", "heading": "Status", "paragraphs": ["Read the status screen."]}],
    })
    assert draft.status_code == 200, draft.text
    draft_id = draft.json()["id"]
    path = f"{KNOWLEDGE}/{draft_id}"
    assert http.post(path, headers=headers, json={"revision": 1, "action": "approve"}).status_code == 200
    assert http.post(path, headers=headers, json={"revision": 1, "action": "approve"}).status_code == 409

    process_knowledge(engine, Embedding(broken=True), MODEL, learn=False)
    with engine.begin() as db:
        params = {"id": draft_id}
        assert not db.scalar(text("""SELECT current FROM evidence_documents d JOIN knowledge_drafts k
            USING(organization_id,source_id,version) WHERE k.id=:id"""), params)
        db.execute(text("UPDATE knowledge_drafts SET due_at=now() WHERE id=:id"), params)

    process_knowledge(engine, Embedding(), MODEL, learn=False)
    item = next(d for d in http.get(KNOWLEDGE).json()["drafts"] if d["id"] == draft_id)
    assert item["status"] == "published"
    assert http.post(path, headers=headers, json={"revision": item["revision"], "action": "withdraw"}).status_code == 200
    with engine.connect() as db:
        assert db.scalar(text("""SELECT NOT current AND revoked_at IS NOT NULL FROM evidence_documents d
            JOIN knowledge_drafts k USING(organization_id,source_id,version) WHERE k.id=:id"""), {"id": draft_id})


def test_manual_resolution_confirmation_and_reopen(client):
    http, password = client
    employee = login(http, "employee", password)
    created = post(http, "", {
        "summary": "Synthetic case eligible for private search", "description": "Test client shows FY-129",
        "reported_impact": "individual",
    }, employee).json()
    path = "/" + created["id"]
    staff = login(http, "engineer", password)
    assigned = post(http, path + "/assign", {"expected_version": created["row_version"],
        "queue_id": str(fixture_id("Manual Triage")), "assignee_id": str(fixture_id("engineer")),
        "reason": "Synthetic support investigation."}, staff)
    assert assigned.status_code == 200, assigned.text
    result = post(http, path + "/transitions", {"expected_version": assigned.json()["row_version"],
        "action": "resolve", "reason": "Recorded the observed test outcome.", "outcome": "Test access worked."}, staff)
    assert result.status_code == 200
    engine = http.app.state.engine
    process_knowledge(engine, Embedding(), MODEL, learn=True)
    with engine.connect() as db:
        user = db.execute(text("SELECT organization_id,id FROM users WHERE login='engineer'")).one()
        scope = EvidenceScope(user.organization_id, user.id, "staff", fixture_id("Manual Triage"))
        unconfirmed = search(db, scope, "FY-129", embedding=[1.0] + [0.0] * 767)
        assert unconfirmed[0].payload["observed_outcome"] == "unconfirmed"
        requester = EvidenceScope(user.organization_id, fixture_id("employee"), "employee")
        assert not search(db, requester, "FY-129", embedding=[1.0] + [0.0] * 767)
    confirm = KNOWLEDGE + "/tickets" + path + "/confirmation"
    body = {"confirmed": True, "expected_version": result.json()["row_version"]}
    assert http.post(confirm, headers=staff, json=body).status_code == 403
    employee = login(http, "employee", password)
    for _ in range(2):
        assert http.post(confirm, headers=employee, json=body).json() == {"outcome": "confirmed"}
    assert http.get(TICKETS + path).json()["engineer_outcome"] == "confirmed"
    process_knowledge(engine, Embedding(), MODEL, learn=True)
    with engine.connect() as db:
        confirmed = search(db, scope, "FY-129", embedding=[1.0] + [0.0] * 767)
        assert len(confirmed) == 1 and confirmed[0].payload["observed_outcome"] == "confirmed"
        assert confirmed[0].version > unconfirmed[0].version
    assert post(http, path + "/transitions", {"action": "reopen", "expected_version": body["expected_version"],
        "reason": "The synthetic issue recurred."}, employee).status_code == 200
    assert http.post(confirm, headers=employee, json=body).status_code == 409
    assert http.get(TICKETS + path).json()["engineer_outcome"] == "reopened"
    with engine.connect() as db:
        assert not search(db, scope, "FY-129", embedding=[1.0] + [0.0] * 767)

