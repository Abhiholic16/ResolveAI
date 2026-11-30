"""Transactional clarification commands. Every writer locks the ticket first."""

from uuid import uuid4

from sqlalchemy import text

QUESTION = "What error did you see, and which device were you using?"
DEMO_SUMMARY = "[ResolveAI demo] Request clarification"


def _event(db, ticket, run, wait, actor, kind, status, correlation):
    params = dict(event=uuid4(), audit=uuid4(), correlation=correlation or uuid4(),
                  org=ticket["organization_id"], ticket=ticket["id"], actor=actor,
                  run=run, wait=wait, kind=kind, status=status, previous=ticket["status"])
    db.execute(text("""
        UPDATE tickets SET status = :status, row_version = row_version + 1,
            updated_at = clock_timestamp(), queue_id = CASE WHEN :status = 'in_progress'
                AND :kind IN ('clarification_expired', 'clarification_received') THEN coalesce(queue_id,
                    (SELECT id FROM queues WHERE organization_id = :org AND slug = 'manual-triage'))
                ELSE queue_id END WHERE id = :ticket
    """), params)
    db.execute(text("""
        INSERT INTO domain_events
            (id, organization_id, ticket_id, actor_id, run_id, type, from_status, to_status, row_version)
        SELECT :event, :org, id, :actor, :run, :kind, :previous, status, row_version
        FROM tickets WHERE id = :ticket
    """), params)
    db.execute(text("""
        INSERT INTO audit_events (id, organization_id, ticket_id, event_id, correlation_id, resource_id)
        VALUES (:audit, :org, :ticket, :event, :correlation, :wait)
    """), params)
    return params["event"]


def open_wait(db, lease, wait_id):
    ticket = db.execute(text("SELECT * FROM tickets WHERE id = :ticket"), lease.params).mappings().one()
    params = {**lease.params, "wait": wait_id, "generation": ticket["generation"]}
    db.execute(text("""
        INSERT INTO human_waits (id, organization_id, ticket_id, run_id, generation, deadline)
        VALUES (:wait, :organization, :ticket, :run, :generation, clock_timestamp() + interval '24 hours')
    """), params)
    db.execute(text("UPDATE workflow_runs SET state = 'waiting_for_clarification' WHERE id = :run"), params)
    _event(db, ticket, lease.run, wait_id, None, "clarification_requested",
           "awaiting_employee", None)


def lookup(db, ticket_id, wait_id):
    return db.execute(text("""
        SELECT * FROM human_waits WHERE ticket_id = :ticket AND id = :wait FOR UPDATE
    """), {"ticket": ticket_id, "wait": wait_id}).mappings().one_or_none()


def settle(db, ticket, wait, *, actor=None, correlation=None, invalidating=False):
    if wait["outcome"] is not None:
        return False
    run_state = db.scalar(text("SELECT state FROM workflow_runs WHERE id = :run FOR UPDATE"),
                          {"run": wait["run_id"]})
    due = db.scalar(text("SELECT clock_timestamp() >= :deadline"), {"deadline": wait["deadline"]})
    if invalidating or wait["generation"] != ticket["generation"]:
        outcome, kind = "invalidated", "wait_invalidated"
    elif run_state != "waiting_for_clarification":
        return False
    elif due:
        outcome, kind = "timeout", "clarification_expired"
    elif actor is not None:
        outcome, kind = "reply", "clarification_received"
    else:
        return False

    status = ticket["status"] if outcome == "invalidated" else "in_progress"
    event = _event(db, ticket, wait["run_id"], wait["id"], actor if outcome != "timeout" else None,
                   kind, status, correlation)
    params = dict(wait=wait["id"], event=event, outcome=outcome, job=uuid4(),
                  run=wait["run_id"], ticket=ticket["id"], org=ticket["organization_id"])
    db.execute(text("""
        UPDATE human_waits SET outcome = :outcome, terminal_event_id = :event WHERE id = :wait
    """), params)
    if outcome != "invalidated":
        db.execute(text("UPDATE workflow_runs SET state = 'active' WHERE id = :run"), params)
        db.execute(text("""
            INSERT INTO jobs (id, organization_id, ticket_id, event_id, run_id, kind)
            VALUES (:job, :org, :ticket, :event, :run, 'continuation')
            ON CONFLICT (kind, event_id) DO NOTHING
        """), params)
    return outcome == "reply"


def expire_due(engine):
    with engine.begin() as db:
        ticket = db.execute(text("""
            SELECT t.* FROM human_waits w JOIN tickets t ON t.id = w.ticket_id
            WHERE w.outcome IS NULL AND w.deadline <= clock_timestamp()
            ORDER BY w.deadline, w.id LIMIT 1 FOR UPDATE OF t SKIP LOCKED
        """)).mappings().one_or_none()
        if ticket is None:
            return
        wait_id = db.scalar(text("""
            SELECT id FROM human_waits WHERE ticket_id = :ticket AND outcome IS NULL
        """), {"ticket": ticket["id"]})
        if wait_id is not None:
            settle(db, ticket, lookup(db, ticket["id"], wait_id))
