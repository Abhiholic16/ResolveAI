"""Real PostgreSQL queue, process-crash, and saver integration regressions."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.seed_demo import fixture_id
from app.worker import process, run_intake
from app.worker_checkpoint import FencedSaver
from app.worker_store import Lease, LeaseLost, WorkerStore
from test_auth import client, store  # noqa: F401
from test_tickets import create, login, post


@pytest.fixture
def job(client):
    http, password = client
    headers = login(http, "employee", password)
    key = "worker-" + uuid4().hex
    result = create(http, headers, key)
    assert result.status_code == 201, result.text
    ticket_id = result.json()["id"]
    yield WorkerStore(http.app.state.engine), ticket_id, http, password
    with http.app.state.engine.begin() as db:
        db.execute(text("""
            UPDATE jobs SET state = 'cancelled'
            WHERE ticket_id = :ticket AND state IN ('queued', 'running', 'retry_scheduled')
        """), {"ticket": ticket_id})


def fetch(store, ticket_id):
    with store.engine.connect() as db:
        return db.execute(text("""
            SELECT j.state, j.attempts, j.fence, j.last_error, j.lease_owner,
                r.state AS run_state, r.node_visits, t.status AS ticket_status, t.row_version,
                (SELECT count(*) FROM step_executions WHERE run_id = r.id) AS effects,
                (SELECT max(watermark) FROM graph_checkpoints WHERE run_id = r.id) AS watermark,
                (SELECT count(*) FROM graph_pending_writes WHERE run_id = r.id) AS pending
            FROM jobs j JOIN workflow_runs r ON r.id = j.run_id JOIN tickets t ON t.id = j.ticket_id
            WHERE t.id = :ticket
        """), {"ticket": ticket_id}).mappings().one()


def expire(store, lease):
    with store.engine.begin() as db:
        db.execute(text("""
            UPDATE jobs SET lease_expires_at = clock_timestamp() - interval '1 second' WHERE id = :job
        """), lease.params)


def assert_completed(store, ticket):
    row = fetch(store, ticket)
    assert (row.state, row.run_state, row.effects, row.node_visits) == ("succeeded", "completed", 1, 1)
    assert row.watermark == 1 and row.pending > 0 and row.lease_owner is None
    assert (row.ticket_status, row.row_version) == ("submitted", 1)


def test_competing_claims_and_idempotent_execution(job):
    store, ticket, _, _ = job
    barrier = Barrier(2, timeout=10)

    def claim(owner):
        barrier.wait()
        return store.claim(owner)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(claim, ["worker-a", "worker-b"])
    assert (first is None) != (second is None)
    lease = first or second
    process(store, lease)
    assert_completed(store, ticket)
    process(store, lease)
    assert_completed(store, ticket)
    assert store.claim("worker-c") is None


@pytest.mark.parametrize("crash_after_commit", [False, True])
def test_process_death_and_fenced_recovery(job, crash_after_commit, monkeypatch):
    store, ticket, _, _ = job
    code = """
import os
import sys
from sqlalchemy import text
from app.database import make_engine
from app.settings import Settings
from app.seed_demo import fixture_id
from app.worker import process, run_intake
from app.worker_store import WorkerStore

store = WorkerStore(make_engine(Settings()))
record = store.record_intake
after_commit = sys.argv[1] == "True"

def crash(lease):
    if after_commit:
        record(lease)
        os._exit(93)
    with store.fenced(lease) as db:
        db.execute(text('UPDATE workflow_runs SET node_visits = 99 WHERE id = :run'), lease.params)
        os._exit(93)

store.record_intake = crash
lease = store.claim("killed-worker")
print(lease.job, lease.run, lease.ticket, lease.organization, flush=True)
process(store, lease)
"""
    result = subprocess.run([sys.executable, "-c", code, str(crash_after_commit)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 93, result.stderr
    stale = Lease(*map(UUID, result.stdout.split()), "killed-worker", 1, 1)
    before = fetch(store, ticket)
    assert (before.effects, before.node_visits, before.watermark) == (
        int(crash_after_commit), int(crash_after_commit), 0,
    )
    expire(store, stale)
    recovered = store.claim("successor")
    assert recovered and recovered.fence == stale.fence + 1
    saver = FencedSaver(store, stale)
    config = saver.config("stale-checkpoint")
    stale_writes = [
        lambda: store.record_intake(stale),
        lambda: store.heartbeat(stale.owner, stale),
        lambda: saver.put(config, {"id": "stale", "channel_values": {}}, {}, {}),
        lambda: saver.put_writes(config, [("intake_recorded", True)], "stale-task"),
    ]
    for write in stale_writes:
        with pytest.raises(LeaseLost):
            write()
    assert fetch(store, ticket).pending == before.pending
    if crash_after_commit:
        def must_skip(_):
            pytest.fail("A committed node was executed again")
        monkeypatch.setattr(store, "record_intake", must_skip)
    process(store, recovered)
    assert_completed(store, ticket)


def test_retry_delay_and_terminal_failure(job, monkeypatch):
    store, ticket, _, _ = job

    def fail(_store, _lease):
        raise ValueError("Synthetic failure")

    monkeypatch.setattr("app.worker.run_intake", fail)
    for attempt in range(1, store.max_attempts + 1):
        lease = store.claim("retry-worker")
        assert lease and lease.attempts == attempt
        process(store, lease)
        row = fetch(store, ticket)
        assert row.last_error == "workflow_error" and row.effects == 0
        assert store.claim("too-early") is None
        if attempt < store.max_attempts:
            assert row.state == "retry_scheduled" and row.run_state == "active"
            with store.engine.begin() as db:
                db.execute(text("UPDATE jobs SET available_at = clock_timestamp() WHERE id = :job"),
                           lease.params)
    assert row.state == "failed" and row.run_state == "failed"


def test_manual_assignment_fences_a_running_job(job):
    store, ticket, http, password = job
    lease = store.claim("worker")
    assert lease
    headers = login(http, "engineer", password)
    response = post(http, "/" + ticket + "/assign", {
        "expected_version": 1, "queue_id": str(fixture_id("Manual Triage")),
        "assignee_id": str(fixture_id("engineer")), "reason": "Manual takeover",
    }, headers)
    assert response.status_code == 200, response.text
    with pytest.raises(LeaseLost):
        store.record_intake(lease)
    row = fetch(store, ticket)
    assert (row.state, row.run_state, row.effects) == ("cancelled", "cancelled", 0)


def test_checkpoint_read_is_scoped_to_the_current_attempt(job):
    store, ticket, _, _ = job
    lease = store.claim("projection-owner")
    assert lease
    run_intake(store, lease)
    saver = FencedSaver(store, lease)
    projection = saver.get_tuple(saver.config(None))
    assert projection and projection.checkpoint["channel_values"]["intake_recorded"] is True
    saver.put_writes(projection.config, [("test_output", True)], "saver-smoke")
    assert ("saver-smoke", "test_output", True) in saver.get_tuple(projection.config).pending_writes

    expire(store, lease)
    successor = store.claim("projection-successor")
    assert successor
    recovered = FencedSaver(store, successor, base_watermark=1)
    assert recovered.get_tuple(projection.config) is None
    process(store, successor)
    assert_completed(store, ticket)
