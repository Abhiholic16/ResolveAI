"""PostgreSQL tests for durable clarification, dispatch and worker bounds."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.human_waits import DEMO_SUMMARY, expire_due
from app.worker import process, run_intake
from app.worker_store import LeaseLost, WorkerStore
from test_auth import client, store  # noqa: F401
from test_tickets import TICKETS, login, post
from test_worker import expire, job  # noqa: F401


@pytest.fixture
def paused(client):
    http, password = client
    headers = login(http, "employee", password)
    worker = WorkerStore(http.app.state.engine, demo_clarification=True)
    result = post(http, "", {"summary": DEMO_SUMMARY, "description": "Synthetic question.",
                             "reported_impact": "individual"}, headers)
    assert result.status_code == 201
    ticket = result.json()["id"]
    lease = worker.claim("intake")
    assert str(lease.ticket) == ticket
    process(worker, lease)
    detail = http.get(TICKETS + "/" + ticket).json()
    assert detail["status"] == "awaiting_employee", detail
    assert detail["active_wait"]["kind"] == "clarification"
    yield worker, http, headers, ticket, detail["active_wait"]["id"]


def message(http, headers, ticket, wait=None, key=None):
    payload = {"body": "Synthetic reply", "audience": "public"}
    if wait:
        payload["wait_id"] = wait
    response = post(http, "/" + ticket + "/messages", payload, headers, key)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize("past_deadline", [False, True])
def test_timeout_and_matching_reply_race(paused, past_deadline):
    worker, http, headers, ticket, wait = paused
    assert not message(http, headers, ticket)["advanced_wait"]
    assert post(http, "/" + ticket + "/messages", {
        "body": "Unknown wait", "audience": "public", "wait_id": str(uuid4()),
    }, headers).status_code == 404
    assert worker.claim("idle") is None
    if past_deadline:
        with worker.engine.begin() as db:
            db.execute(text("UPDATE human_waits SET deadline = clock_timestamp() WHERE id = :wait"),
                       {"wait": wait})

    barrier = Barrier(3, timeout=10)
    key = uuid4().hex

    def reply():
        barrier.wait()
        return message(http, headers, ticket, wait, key)

    def sweep():
        barrier.wait()
        expire_due(worker.engine)

    with ThreadPoolExecutor(max_workers=3) as pool:
        first, duplicate, timeout = pool.submit(reply), pool.submit(reply), pool.submit(sweep)
        answer = first.result(timeout=15)
        assert duplicate.result(timeout=15) == answer
        timeout.result(timeout=15)
    assert answer["advanced_wait"] is not past_deadline
    assert not message(http, headers, ticket, wait)["advanced_wait"]
    with worker.engine.connect() as db:
        terminal = db.execute(text("""
            SELECT w.outcome, e.type, a.resource_id, j.state
            FROM human_waits w JOIN domain_events e ON e.id = w.terminal_event_id
                JOIN audit_events a ON a.event_id = e.id JOIN jobs j ON j.event_id = e.id
            WHERE w.id = :wait
        """), {"wait": wait}).one()
        assert tuple(terminal[:2]) == (("timeout", "clarification_expired") if past_deadline
                                      else ("reply", "clarification_received"))
        assert str(terminal.resource_id) == wait and terminal.state == "queued"

    stale = worker.claim("simulated-crash")
    assert stale.kind == "continuation" and stale.fence == 2
    run_intake(worker, stale)  # Abandon after resume projection, before committing the effect.
    expire(worker, stale)
    successor = worker.claim("replacement")
    assert successor.fence == 3
    with pytest.raises(LeaseLost):
        worker.finish(stale)
    process(worker, successor)
    assert worker.claim("no-duplicate") is None
    with worker.engine.connect() as db:
        assert db.execute(text("""
            SELECT j.state, j.attempts, r.state, (SELECT count(*) FROM step_executions WHERE run_id = r.id)
            FROM jobs j JOIN workflow_runs r ON r.id = j.run_id WHERE j.id = :job
        """), successor.params).one() == ("succeeded", 2, "escalated", 2)


def test_cancellation_invalidates_wait(paused):
    worker, http, headers, ticket, wait = paused
    detail = http.get(TICKETS + "/" + ticket).json()
    cancelled = post(http, "/" + ticket + "/transitions", {
        "action": "cancel", "expected_version": detail["row_version"], "reason": "Synthetic cancellation",
    }, headers)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["active_wait"] is None
    assert not message(http, headers, ticket, wait)["advanced_wait"]
    assert worker.claim("no-work") is None
    with worker.engine.connect() as db:
        assert db.scalar(text("SELECT outcome FROM human_waits WHERE id = :wait"), {"wait": wait}) == "invalidated"


@pytest.mark.parametrize("renewal_fails", [False, True])
def test_periodic_renewal_and_loss(job, monkeypatch, renewal_fails):
    worker, _, _, _ = job
    worker.lease_seconds = 3
    lease = worker.claim("long-operation")
    heartbeat = worker.heartbeat
    renewed = Event()
    observations = []

    def wrapped(owner, active):
        if observations and renewal_fails:
            renewed.set()
            raise OperationalError(None, None, RuntimeError("Synthetic outage"))
        heartbeat(owner, active)
        with worker.engine.connect() as db:
            observations.append(db.scalar(text("SELECT lease_expires_at FROM jobs WHERE id = :job"), active.params))
        if len(observations) > 1:
            renewed.set()

    def wait_for_renewal(store, active):
        assert renewed.wait(5)
        if renewal_fails:
            assert active.interrupted.wait(5)
        return run_intake(store, active)

    monkeypatch.setattr(worker, "heartbeat", wrapped)
    monkeypatch.setattr("app.worker.run_intake", wait_for_renewal)
    process(worker, lease)
    with worker.engine.connect() as db:
        state = db.scalar(text("SELECT state FROM jobs WHERE id = :job"), lease.params)
    if renewal_fails:
        assert state == "running" and lease.interrupted.is_set()
        expire(worker, lease)
        assert worker.claim("recovered").fence == lease.fence + 1
    else:
        assert state == "succeeded" and observations[-1] > observations[0]


def test_retention_protects_wait_checkpoint(paused):
    worker, _, _, ticket, _ = paused
    with worker.engine.begin() as db:
        db.execute(text("""
            UPDATE graph_checkpoints SET created_at = clock_timestamp() - interval '31 days'
            WHERE run_id = (SELECT id FROM workflow_runs WHERE ticket_id = :ticket)
        """), {"ticket": ticket})
        db.execute(text("INSERT INTO worker_heartbeats VALUES ('old', clock_timestamp() - interval '8 days')"))
    worker.retain()
    with worker.engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM graph_checkpoints")) > 0
        assert not db.scalar(text("SELECT 1 FROM worker_heartbeats WHERE worker_id = 'old'"))


def test_takeover_charges_only_the_expired_lease_segment(job):
    worker, _, _, _ = job
    stale = worker.claim("crashed-before-outage")
    with worker.engine.begin() as db:
        db.execute(text("""
            UPDATE jobs SET attempt_started_at = clock_timestamp() - interval '5 minutes 2 seconds',
                lease_expires_at = clock_timestamp() - interval '5 minutes'
            WHERE id = :job
        """), stale.params)
    successor = worker.claim("after-outage")
    assert successor and successor.fence == stale.fence + 1
    assert 115 < worker.budget_remaining(successor) < 119
    process(worker, successor)
    with worker.engine.connect() as db:
        assert db.scalar(text("SELECT active_ms FROM workflow_runs WHERE id = :run"), successor.params) in range(2000, 5000)
