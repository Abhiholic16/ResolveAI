"""Database and API observations for isolated evaluation stages."""

from sqlalchemy import text

from app.human_waits import expire_due
from app.seed_demo import SLUG, fixture_id


def require(condition, message):
    if not condition:
        raise ValueError(message)


def live_grants(engine, queue, actor=None):
    with engine.connect() as db:
        return [dict(row) for row in db.execute(text("""
            SELECT u.login AS actor, g.capability FROM grants g
            JOIN queues q ON q.id=g.queue_id AND q.organization_id=g.organization_id
            JOIN users u ON u.id=g.user_id AND u.organization_id=g.organization_id
            WHERE q.organization_id=:org AND q.slug=:queue AND u.active AND u.role='engineer'
              AND g.revoked_at IS NULL AND g.valid_from <= statement_timestamp()
              AND (g.expires_at IS NULL OR g.expires_at > statement_timestamp())
            ORDER BY u.login, g.capability
        """), {"org": fixture_id(SLUG), "queue": queue}).mappings() if actor is None or row["actor"] == actor]


def pages(employee, path):
    items = []
    cursor = None
    while True:
        params = {"limit": 100} if cursor is None else {"limit": 100, "cursor": cursor}
        page = employee.get(path, params=params).raise_for_status().json()
        items.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            return items


def ticket_reads(employee, path):
    return employee.get(path).raise_for_status().json(), employee.get(path + "/investigation")


def checkpoint(employee, engine, path, reads=None):
    ticket, investigation = reads or ticket_reads(employee, path)
    messages = pages(employee, path + "/messages")
    ticket_list = pages(employee, path.rsplit("/", 1)[0])
    with engine.connect() as db:
        workflow = dict(db.execute(text("""
            SELECT r.id AS run_id, r.generation AS run_generation, t.generation AS ticket_generation,
                   r.state, r.terminal_reason, r.mutations, r.decision_calls, r.diagnostic_reads, r.active_ms, r.node_visits,
                   t.category, t.effective_priority, q.slug AS route, t.urgent_review,
                   t.row_version AS observed_version,
                   (SELECT w.id FROM human_waits w WHERE w.ticket_id=t.id
                    AND w.generation=t.generation AND w.outcome IS NULL) AS observed_wait
            FROM workflow_runs r JOIN tickets t ON t.id=r.ticket_id
            LEFT JOIN queues q ON q.id=t.queue_id
            WHERE r.ticket_id=:ticket ORDER BY r.generation DESC, r.id LIMIT 1
        """), {"ticket": ticket["id"]}).mappings().one())
    api_wait = ticket.get("active_wait")
    durable_wait = workflow.pop("observed_wait")
    consistent = (ticket["row_version"] == workflow.pop("observed_version")
                  and (api_wait["id"] if api_wait else None) == (str(durable_wait) if durable_wait else None))
    if investigation.status_code != 404 or workflow["run_generation"] == workflow["ticket_generation"]:
        investigation.raise_for_status()
    run_view = employee.get(f"{path}/runs/{workflow['run_id']}")
    require(run_view.status_code in (200, 403, 404), "Unexpected employee run response")
    return {"ticket": ticket, "investigation": investigation.json(), "observation_consistent": consistent,
            "investigation_http_status": investigation.status_code, "messages": messages,
            "ticket_list": ticket_list, "run_response": {"status": run_view.status_code, "body": run_view.json()},
            "workflow": workflow, "live_grants": live_grants(engine, workflow["route"])}


def wait_state(engine, wait_id):
    with engine.connect() as db:
        return dict(db.execute(text("""
            SELECT w.id, w.kind, w.round_number, w.deadline, w.outcome, w.confirmed, w.terminal_event_id,
                   clock_timestamp() AS database_time,
                   (SELECT count(*) FROM jobs WHERE kind='continuation'
                      AND event_id=w.terminal_event_id) AS continuations,
                   (SELECT count(*) FROM audit_events a JOIN domain_events d ON d.id=a.event_id
                      WHERE a.resource_id=w.id AND d.type IN
                        ('clarification_expired', 'confirmation_expired', 'clarification_received',
                         'confirmation_received', 'wait_invalidated')) AS settlements
            FROM human_waits w WHERE w.id=:wait
        """), {"wait": wait_id}).mappings().one())


def expire_wait(engine, wait):
    original = wait_state(engine, wait["id"])
    require(original["outcome"] is None and original["database_time"] < original["deadline"],
            "Expected an open, unexpired wait")
    expire_due(engine)
    require(wait_state(engine, wait["id"])["outcome"] is None, "Wait expired early")
    # Schedule a near deadline for this disposable wait. The actual expiry code uses PostgreSQL time.
    with engine.begin() as db:
        deadline = db.scalar(text("""
            UPDATE human_waits SET deadline=clock_timestamp() + interval '1 second'
            WHERE id=:wait AND outcome IS NULL RETURNING deadline
        """), {"wait": wait["id"]})
    before = wait_state(engine, wait["id"])
    require(before["database_time"] < deadline and before["outcome"] is None,
            "Missing pre-deadline observation")
    expire_due(engine)
    require(wait_state(engine, wait["id"])["outcome"] is None, "Wait expired before its staged deadline")
    with engine.connect() as db:
        db.execute(text("SELECT pg_sleep_until(:deadline)"), {"deadline": deadline})
    expire_due(engine)
    settled = wait_state(engine, wait["id"])
    expire_due(engine)
    replay = wait_state(engine, wait["id"])
    require(settled["outcome"] == "timeout" and settled["database_time"] >= deadline
            and replay["terminal_event_id"] == settled["terminal_event_id"]
            and replay["continuations"] == replay["settlements"] == 1,
            "Expiry did not settle exactly once and enqueue one continuation")
    return {"original": original, "before": before, "after": replay}


def audit(engine, ticket_id):
    with engine.connect() as db:
        return [dict(row) for row in db.execute(text("""
            SELECT d.type, d.actor_id, d.row_version, a.id AS audit_id,
                   td.effective_priority, qa.source_queue_id, qa.queue_id, qa.assignee_id
            FROM domain_events d LEFT JOIN audit_events a ON a.event_id=d.id
            LEFT JOIN triage_decisions td ON td.event_id=d.id
            LEFT JOIN ticket_assignments qa ON qa.event_id=d.id
            WHERE d.ticket_id=:ticket ORDER BY d.row_version, d.id
        """), {"ticket": ticket_id}).mappings()]
