"""Scoped ticket reads and atomic, idempotent PostgreSQL commands."""

from contextlib import contextmanager
from hashlib import sha256
import json
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import Connection, func, insert, text, update as sql_update

from app.applicability import clarification_question, supporting_evidence
from app.auth import read_session
from app.evidence import Citation, EvidenceScope, read_citation, search
from app.human_waits import CONFIRMATION_QUESTION, INVESTIGATION_QUESTION, QUESTION, lookup, settle
from app.session_api import AuthError, request_token
from app.ticket_models import AuditEvent, DomainEvent, Job, Ticket, TicketMessage
from app.worker_investigation import attempt_for, read_guidance, requester_scope

router = APIRouter(prefix="/api/v1/tickets", tags=["Tickets"])
operations = APIRouter(prefix="/api/v1/operations", tags=["Operations"])
Impact = Literal["broad", "team", "individual"]
Urgency = Literal["immediate", "time_sensitive", "routine"]
Category = Literal["vpn_connectivity", "identity_access", "email_collaboration", "software_apps", "other_unknown"]
Priority = Literal["p1", "p2", "p3", "p4"]
Status = Literal["submitted", "in_progress", "awaiting_employee", "awaiting_approval", "resolved", "closed", "cancelled"]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
MATRIX = {
    "broad": {"immediate": "p1", "time_sensitive": "p2", "routine": "p3"},
    "team": {"immediate": "p2", "time_sensitive": "p3", "routine": "p4"},
    "individual": {"immediate": "p3", "time_sensitive": "p4", "routine": "p4"},
}
PUBLIC = ("id", "reference", "summary", "description", "reported_impact", "status",
          "row_version", "created_at", "updated_at", "public_outcome")
STAFF = ("category", "verified_impact", "verified_urgency", "effective_priority",
         "routing_policy_version", "queue_id", "assignee_id", "urgent_review")


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Intake(Payload):
    summary: Short
    description: Body
    reported_impact: Impact
    device_hint: Short | None = None
    service_hint: Short | None = None


class Message(Payload):
    body: Body
    audience: Literal["public", "internal"]
    wait_id: UUID | None = None
    confirmed: bool | None = None


class Versioned(Payload):
    expected_version: Annotated[int, Query(ge=1, le=9223372036854775807)] | None = None
    reason: Short


class Triage(Versioned):
    category: Category
    verified_impact: Impact
    verified_urgency: Urgency
    effective_priority: Priority


class Assignment(Versioned):
    queue_id: UUID
    assignee_id: UUID | None = None


class Transition(Versioned):
    action: Literal["resolve", "close", "cancel", "reopen"]
    outcome: Body | None = None
    verified_root_cause: Body | None = None


class TicketFilters(Payload):
    status: Status | None = None
    category: Category | None = None
    priority: Priority | None = None
    queue: UUID | None = None
    assignment: UUID | Literal["unassigned", "mine"] | None = None
    cursor: str | None = None
    limit: Annotated[int, Query(ge=1, le=100)] = 25


class Page(Payload):
    cursor: str | None = None
    limit: Annotated[int, Query(ge=1, le=100)] = 25


class AuditPage(Page):
    ticket_id: UUID | None = None
    correlation_id: UUID | None = None


def fail(status, code, message):
    raise AuthError(status, code, message)


def forbidden():
    fail(403, "forbidden", "Your account cannot perform this action.")


def missing():
    fail(404, "not_found", "The requested record was not found.")


def conflict(message):
    fail(409, "conflict", message)


def execute(db, sql, **params):
    return db.execute(text(sql), params)


@contextmanager
def authorized(request: Request, write=False):
    token = request_token(request)
    with request.app.state.engine.begin() as db:
        if not write:
            db.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        principal = read_session(db, token) if token else None
        if principal is None:
            fail(401, "authentication_required", "Sign in to continue.")
        if write:
            execute(db, "SELECT id FROM organizations WHERE id = :org FOR UPDATE",
                    org=principal.actor.organization_id)
            principal = read_session(db, token)
            if principal is None:
                fail(401, "authentication_required", "Sign in to continue.")
        yield db, principal


def scope(principal):
    actor = principal.actor
    params = {"org": actor.organization_id, "actor": actor.id}
    if actor.role == "employee":
        return "t.requester_id = :actor", params
    queues = [g.queue_id for g in principal.grants if g.capability == "queue.read"]
    backlog = principal.allows("ticket.backlog")
    if actor.role != "engineer" or not (queues or backlog):
        return "FALSE", params
    params.update(queues=queues, backlog=backlog)
    return "(t.queue_id = ANY(CAST(:queues AS uuid[])) OR (:backlog AND t.queue_id IS NULL AND t.status = 'submitted'))", params


def ticket(db, principal, ticket_id, lock=False):
    clause, params = scope(principal)
    row = execute(db, f"""SELECT t.* FROM tickets t WHERE t.organization_id = :org
                        AND {clause} AND t.id = :id {"FOR UPDATE" if lock else ""}""",
                  **params, id=ticket_id).mappings().one_or_none()
    if row is None:
        missing()
    return row


def actions(row, principal):
    staff = principal.actor.role == "engineer"
    status = row["status"]
    result = ["message"]
    if staff and status in ("submitted", "in_progress"):
        if row["queue_id"] is not None:
            result.append("triage_override")
        if any(g.capability == "queue.assign" and principal.allows("queue.read", g.queue_id)
               for g in principal.grants):
            result.append("assign")
    if status == "in_progress" and staff:
        result.append("resolve")
    if status == "resolved" and staff:
        result.append("close")
    if status in ("resolved", "closed"):
        result.append("reopen")
    if status in ("submitted", "in_progress", "awaiting_employee"):
        result.append("cancel")
    return result


def project(db, row, principal):
    result = {key: row[key] for key in PUBLIC if key != "public_outcome"}
    result["public_outcome"] = execute(db, """SELECT o.outcome FROM ticket_outcomes o
        JOIN domain_events e ON e.id = o.event_id WHERE e.ticket_id = :ticket
        ORDER BY e.row_version DESC LIMIT 1""", ticket=row["id"]).scalar()
    result["allowed_actions"] = actions(row, principal)
    result["active_wait"] = None
    if principal.actor.role == "employee":
        wait = execute(db, """SELECT w.id, w.deadline, w.kind, r.graph_version, s.question
            FROM human_waits w JOIN workflow_runs r ON r.id = w.run_id
            LEFT JOIN step_executions s ON s.run_id = w.run_id AND s.sequence = w.round_number + 1
                AND s.outcome = 'clarification' AND w.kind = 'clarification'
            WHERE w.ticket_id = :ticket AND w.generation = :generation AND w.outcome IS NULL""",
                       ticket=row["id"], generation=row["generation"]).mappings().one_or_none()
        if wait:
            question = QUESTION
            if wait["kind"] == "confirmation":
                question = CONFIRMATION_QUESTION
            elif wait["graph_version"] == "phase3-v1":
                question = wait["question"] or clarification_question(
                    db, requester_scope(row), row["description"], INVESTIGATION_QUESTION,
                )
            result["active_wait"] = {key: wait[key] for key in ("id", "deadline", "kind")} | {"question": question}
    if principal.actor.role == "engineer":
        result.update({key: row[key] for key in STAFF})
        wait = execute(db, """
            SELECT w.id, w.deadline FROM human_waits w JOIN workflow_runs r ON r.id = w.run_id
            WHERE w.ticket_id = :ticket AND w.generation = :generation AND w.outcome IS NULL
                AND w.kind = 'clarification' AND r.graph_version = 'phase3-v1'
                AND w.deadline > clock_timestamp()
        """, ticket=row["id"], generation=row["generation"]).mappings().one_or_none()
        result["engineer_suggestion_wait"] = dict(wait) if wait and row["queue_id"] is not None else None
    return result


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def replay(db, command):
    previous = execute(db, """SELECT digest, ticket_id, resource_id FROM request_idempotency
        WHERE organization_id = :org AND actor_id = :actor AND operation = :operation AND key = :key""",
                       **command).mappings().one_or_none()
    if previous and previous["digest"] != command["digest"]:
        conflict("This submission key was already used for different data.")
    return previous


def command_params(principal, operation, key, payload, ticket_id=None):
    exclude = {"confirmed"} if isinstance(payload, Message) and payload.confirmed is None else None
    return dict(org=principal.actor.organization_id, actor=principal.actor.id, operation=operation,
                key=key, digest=digest([ticket_id, payload.model_dump(mode="json", exclude=exclude)]))


def remember(db, command, ticket_id, resource_id):
    execute(db, """INSERT INTO request_idempotency
        (organization_id, actor_id, operation, key, digest, ticket_id, resource_id)
        VALUES (:org, :actor, :operation, :key, :digest, :ticket, :resource)""",
            **command, ticket=ticket_id, resource=resource_id)


def record(db, request, principal, row, kind, *, previous=None, resource=None, run=None, reason=None):
    event = uuid4()
    organization = principal.actor.organization_id
    db.execute(insert(DomainEvent), dict(
        id=event, organization_id=organization, ticket_id=row["id"], actor_id=principal.actor.id,
        run_id=run, type=kind, from_status=previous, to_status=row["status"],
        row_version=row["row_version"],
    ))
    db.execute(insert(AuditEvent), dict(
        id=uuid4(), organization_id=organization, ticket_id=row["id"], event_id=event,
        correlation_id=UUID(request.state.request_id), resource_id=resource or row["id"], reason=reason,
    ))
    return event


@router.post("", status_code=201)
def intake(payload: Intake, request: Request, key: Key):
    with authorized(request, write=True) as (db, principal):
        if principal.actor.role != "employee":
            forbidden()
        command = command_params(principal, "intake", key, payload)
        previous = replay(db, command)
        if previous:
            return project(db, ticket(db, principal, previous["ticket_id"]), principal)
        ticket_id, run_id = uuid4(), uuid4()
        row = db.execute(insert(Ticket).returning(Ticket.__table__), dict(
            id=ticket_id, organization_id=command["org"], requester_id=command["actor"],
            **payload.model_dump(),
        )).mappings().one()
        execute(db, """INSERT INTO workflow_runs
            (id, organization_id, ticket_id, generation, graph_version, state)
            VALUES (:run, :org, :ticket, 1, :graph_version, 'active')""", **command, ticket=ticket_id, run=run_id,
                graph_version="phase3-v1" if request.app.state.settings.phase3_investigation_enabled else "1.3")
        event = record(db, request, principal, row, "submitted", run=run_id)
        db.execute(insert(Job), dict(id=uuid4(), organization_id=command["org"], ticket_id=ticket_id,
                                     event_id=event, run_id=run_id, kind="intake"))
        remember(db, command, ticket_id, ticket_id)
        return project(db, row, principal)


def paginate(db, filters, context, sql, params, order, projector):
    from base64 import urlsafe_b64decode, urlsafe_b64encode
    from datetime import datetime

    cursor_scope = digest(context)
    if filters.cursor:
        try:
            token, timestamp, identifier = json.loads(urlsafe_b64decode(filters.cursor))
            if token != cursor_scope:
                raise ValueError()
            params.update(cursor_at=datetime.fromisoformat(timestamp), cursor_id=UUID(identifier))
        except (ValueError, TypeError, UnicodeError):
            fail(422, "invalid_cursor", "Use a cursor from the current list.")
        sql += f" AND ({order}, t.id) < (:cursor_at, :cursor_id)"
    rows = execute(db, sql + f" ORDER BY {order} DESC, t.id DESC LIMIT :limit",
                   **params, limit=filters.limit + 1).mappings().all()
    page = rows[:filters.limit]
    next_cursor = None
    if len(rows) > filters.limit:
        last = page[-1]
        next_cursor = urlsafe_b64encode(json.dumps(
            [cursor_scope, last[order.split(".")[1]].isoformat(), str(last["id"])]
        ).encode()).decode()
    return {"items": [projector(row) for row in page], "next_cursor": next_cursor}


@router.get("")
def list_tickets(request: Request, filters: Annotated[TicketFilters, Query()]):
    with authorized(request) as (db, principal):
        clause, params = scope(principal)
        if clause == "FALSE":
            forbidden()
        staff = principal.actor.role == "engineer"
        sql = f"SELECT t.* FROM tickets t WHERE t.organization_id = :org AND {clause}"
        query = filters.model_dump(exclude={"cursor", "limit"}, exclude_none=True)
        for field, value in query.items():
            if field != "status" and not staff:
                forbidden()
            column = {"priority": "effective_priority", "queue": "queue_id", "assignment": "assignee_id"}.get(field, field)
            if field == "assignment" and value == "unassigned":
                sql += " AND t.assignee_id IS NULL"
            else:
                sql += f" AND t.{column} = :filter_{field}"
                params[f"filter_{field}"] = principal.actor.id if value == "mine" else value
        return paginate(db, filters, [principal.model_dump(mode="json"), query], sql, params,
                        "t.updated_at", lambda row: project(db, row, principal))


@router.get("/{id}")
def detail(id: UUID, request: Request):
    with authorized(request) as (db, principal):
        row = ticket(db, principal, id)
        return project(db, row, principal) | {
            "has_investigation": bool(visible_investigation_run(db, row)),
            "engineer_outcome": execute(db, """SELECT c.outcome FROM knowledge_cases c JOIN domain_events e ON e.id=c.event_id
                WHERE c.ticket_id=:id ORDER BY e.row_version DESC LIMIT 1""", id=id).scalar(),
        }


def investigation_run(db, row):
    return execute(db, """
        SELECT id, state, terminal_reason, decision_calls, diagnostic_reads, mutations
        FROM workflow_runs WHERE ticket_id = :ticket AND generation = :generation
            AND graph_version = 'phase3-v1'
    """, ticket=row["id"], generation=row["generation"]).mappings().one_or_none()


def visible_investigation_run(db, row):
    run = investigation_run(db, row)
    if run or row["status"] != "in_progress" or not row["assignee_id"]:
        return run

    # Keep an escalated handoff when an engineer takes ownership in the
    # same queue. Transfers and reopens still retire the previous context.
    return execute(db, """
        SELECT w.id, w.state, w.terminal_reason, w.decision_calls, w.diagnostic_reads, w.mutations
        FROM workflow_runs w JOIN domain_events escalated ON escalated.run_id = w.id
            AND escalated.ticket_id = w.ticket_id AND escalated.type = 'investigation_escalated'
        WHERE w.ticket_id = :ticket AND w.generation < :generation
            AND w.graph_version = 'phase3-v1' AND w.state = 'escalated'
            AND NOT EXISTS (
                SELECT 1 FROM domain_events later
                LEFT JOIN ticket_assignments assignment ON assignment.event_id = later.id
                WHERE later.ticket_id = w.ticket_id AND later.row_version > escalated.row_version
                    AND (later.type = 'reopen' OR assignment.queue_id IS DISTINCT FROM assignment.source_queue_id)
            )
        ORDER BY w.generation DESC LIMIT 1
    """, ticket=row["id"], generation=row["generation"]).mappings().one_or_none()


def citation_summary(evidence):
    return {"source_id": evidence.source_id, "version": evidence.version, "chunk_id": evidence.id,
            "title": evidence.title}


def employee_handoff_message(reason):
    # Public explanations never include internal evidence, provider rationale or queue grants.
    return {
        "human_requested": "You asked to speak with IT support.",
        "impact_unverified": "The reported impact needs prompt review by IT support.",
        "confirmation_negative": "You told us the suggested steps did not resolve the issue.",
        "confirmation_not_received": "IT support will follow up because we did not receive a confirmation.",
        "clarification_expired": "The question expired before we received an answer.",
        "conflicting_evidence": "The available information points to different procedures, so IT support will check which applies.",
        "governed_action": "The next step needs authorization from IT support.",
        "report_unverified": "We couldn't match your report to a reviewed procedure that we could safely recommend.",
        "no_progress": "We couldn't match your report and reply to a reviewed procedure that we could safely recommend.",
        "evidence_revoked": "The instructions are no longer available for this ticket.",
    }.get(reason, "The automated review could not provide a verified next step.")


@router.get("/{id}/investigation")
def investigation_detail(id: UUID, request: Request):
    with authorized(request) as (db, principal):
        row = ticket(db, principal, id)
        run = visible_investigation_run(db, row)
        if run is None:
            missing()
        if principal.actor.role == "employee":
            guidance = None
            if run["state"] in ("waiting_for_confirmation", "completed"):
                current = read_guidance(db, row, attempt_for(db, run["id"]))
                if current:
                    support = supporting_evidence(db, requester_scope(row), current)
                    if support is not None:
                        guidance = citation_summary(current) | {"body": current.body}
                        if support:
                            guidance["supporting_citations"] = [citation_summary(source) for source in support]
            state = "needs_review" if run["state"] == "waiting_for_confirmation" and not guidance else run["state"]
            result = dict(state=state, guidance=guidance)
            if state == "escalated":
                result["handoff_message"] = employee_handoff_message(run["terminal_reason"])
            return result

        actor = principal.actor
        classification = execute(db, "SELECT classification_log FROM workflow_runs WHERE id=:run",
                                 run=run["id"]).scalar_one()
        for entry in classification:
            candidates = entry.pop("matches", [])
            if candidates and row["queue_id"] and principal.allows("queue.read", row["queue_id"]):
                entry["references"] = list(execute(db, """
                    SELECT t.reference FROM tickets t JOIN knowledge_cases k ON k.ticket_id=t.id
                    JOIN evidence_documents d ON d.organization_id=t.organization_id
                      AND d.source_id='case-' || replace(t.id::text,'-','') AND d.current
                      AND d.revoked_at IS NULL AND d.queue_id=t.queue_id
                    WHERE t.organization_id=:org AND t.queue_id=:queue AND k.outcome='confirmed'
                      AND t.status IN ('resolved','closed') AND t.reference=ANY(:refs)
                """, org=actor.organization_id, queue=row["queue_id"],
                    refs=[m["reference"] for m in candidates]).scalars())
        overrides = execute(db, """SELECT v.category,b.reason FROM domain_events a JOIN audit_events b ON b.event_id=a.id
            JOIN triage_decisions v ON v.event_id=a.id WHERE a.ticket_id=:ticket
            ORDER BY a.row_version""", ticket=id).mappings()
        classification.extend(dict(category=o.category, reason=o.reason, confidence="Engineer verified")
                              for o in overrides)
        matches = []
        if run["state"] == "escalated" and row["queue_id"] is not None:
            scope = EvidenceScope(actor.organization_id, actor.id, "staff", row["queue_id"])
            matches = [dict(item) for item in search(db, scope, row["description"][:2000], mode="lexical")
                       if item.kind == "historical"]
        return {
            "state": run["state"], "reason": run["terminal_reason"],
            "handoff": investigation_handoff(db, row, run) if run["state"] == "escalated" else None,
            "decision_calls": run["decision_calls"], "diagnostic_reads": run["diagnostic_reads"],
            "matches": matches, "classification": classification,
        }


def investigation_handoff(db, row, run):
    attempt = attempt_for(db, run["id"])
    steps = execute(db, """
        SELECT step_key, outcome FROM step_executions WHERE run_id = :run ORDER BY sequence
    """, run=run["id"]).mappings().all()
    waits = execute(db, """
        SELECT kind, round_number, outcome, confirmed FROM human_waits WHERE run_id = :run
        ORDER BY (kind = 'confirmation'), round_number
    """, run=run["id"]).mappings().all()
    reason = run["terminal_reason"]
    missing = ["Verified root cause", "Verified resolution"]
    next_steps = ["Check the reported symptoms against current evidence and record the observed outcome."]
    if reason == "impact_unverified":
        missing.insert(0, "Verified impact and urgency")
        next_steps.insert(0, "Confirm how many people are affected and whether they have a workaround.")
    elif reason in ("report_unverified", "insufficient_evidence", "clarification_expired"):
        missing.insert(0, "Affected service, exact error and the conditions that reproduce it")
        next_steps.insert(0, "Confirm the service and reproduction conditions with the requester.")
    elif reason == "evidence_revoked":
        next_steps.insert(0, "Find and validate a current procedure before advising the requester.")
    elif reason in ("confirmation_not_received", "confirmation_negative"):
        next_steps.insert(0, "Review the requester’s outcome and identify the first unsuccessful step.")
    guidance = read_guidance(db, row, attempt)
    support = supporting_evidence(db, requester_scope(row), guidance) if guidance else None
    citations = [] if support is None else [citation_summary(source) for source in [guidance, *support]]
    return {
        "overview": {key: row[key] for key in ("reference", "summary", "description", "reported_impact", "status")},
        "confidence": {"estimate": attempt["confidence"] if attempt else None, "kind": "uncalibrated_estimate"},
        "verified_citations": citations,
        "actions": [dict(step) for step in steps],
        "observed_results": [dict(wait) for wait in waits],
        "rationale": {
            "impact_unverified": "The reported scope may need urgent support and still requires impact verification.",
            "report_unverified": "The report and clarification did not establish the applicability of a reviewed procedure.",
            "evidence_missing": "The eligible search did not produce the required approved procedure.",
            "evidence_revoked": "The cited procedure lost eligibility before the outcome could be verified.",
            "model_abstained": "The provider did not recommend issuing the approved procedure.",
            "decision_missing_facts": "The provider identified facts still needed before guidance can be issued.",
            "decision_category_mismatch": "The proposed decision did not match the approved procedure's category.",
            "decision_citation_mismatch": "The proposed decision did not cite exactly the approved sources.",
            "conflicting_evidence": "The reported facts or current procedures conflict.",
            "no_progress": "The latest reply did not narrow down a possible cause.",
            "clarification_limit": "The investigation reached the five-round limit with facts still missing.",
            "retrieval_limit": "The investigation exhausted its knowledge lookup budget.",
            "human_requested": "The requester asked for human support.",
            "governed_action": "The matching procedure requires staff authorization.",
            "confirmation_negative": "The requester reported that the issue persisted after guidance.",
            "confirmation_not_received": "The confirmation deadline passed without a verified outcome.",
            "clarification_expired": "The clarification deadline passed without a matching reply or suggestion.",
        }.get(reason, "Automated investigation ended without a currently verified resolution."),
        "missing_information": missing,
        "next_steps": next_steps,
    }


@router.get("/{id}/evidence/{source_id}/{version}/{chunk_id}")
def direct_evidence(id: UUID, source_id: str, version: int, chunk_id: UUID, request: Request):
    with authorized(request) as (db, principal):
        row = ticket(db, principal, id)
        actor = principal.actor
        if actor.role == "engineer" and row["queue_id"] is None:
            missing()
        audience = "employee" if actor.role == "employee" else "staff"
        citation = Citation(source_id, version, chunk_id)
        evidence = read_citation(
            db, EvidenceScope(actor.organization_id, actor.id, audience, row["queue_id"]), citation,
        )
        if evidence is None and actor.role == "engineer":
            run = investigation_run(db, row)
            current = read_guidance(db, row, attempt_for(db, run["id"])) if run else None
            if current:
                support = supporting_evidence(db, requester_scope(row), current)
                if support is not None:
                    for candidate in [current, *support]:
                        if (candidate.source_id, candidate.version, candidate.id) == (source_id, version, chunk_id):
                            evidence = read_citation(db, requester_scope(row), citation)
                            break
        if evidence is None:
            missing()
        return dict(evidence)


@router.get("/{id}/runs/{run_id}")
def run_detail(id: UUID, run_id: UUID, request: Request):
    with authorized(request) as (db, principal):
        ticket(db, principal, id)
        if principal.actor.role != "engineer":
            missing()
        run = execute(db, """SELECT id, generation, graph_version, state, terminal_reason, active_ms, node_visits
            FROM workflow_runs WHERE organization_id = :org AND ticket_id = :ticket AND id = :run""",
                      org=principal.actor.organization_id, ticket=id, run=run_id).mappings().one_or_none()
        if run is None:
            missing()
        timeline = execute(db, """SELECT id, type, created_at FROM domain_events
            WHERE organization_id = :org AND ticket_id = :ticket AND run_id = :run
            ORDER BY created_at, row_version, id""", org=principal.actor.organization_id,
                           ticket=id, run=run_id).mappings()
        return dict(run, timeline=[dict(event) for event in timeline])


@operations.get("/audit")
def operational_audit(request: Request, page: Annotated[AuditPage, Query()]):
    ticket_id, correlation_id = page.ticket_id, page.correlation_id
    with authorized(request) as (db, principal):
        if not principal.allows("operations.read"):
            forbidden()
        if ticket_id is None and correlation_id is None:
            fail(422, "invalid_input", "Supply a ticket or correlation identifier.")
        return paginate(db, page, [principal.model_dump(mode="json"), ticket_id, correlation_id], """
            SELECT t.id, t.ticket_id, t.correlation_id, t.resource_id, t.created_at,
                e.id AS event_id, e.type, e.actor_id, e.run_id, e.from_status, e.to_status, e.row_version
            FROM audit_events t JOIN domain_events e ON e.id = t.event_id
            WHERE t.organization_id = :org AND (CAST(:ticket AS uuid) IS NULL OR t.ticket_id = :ticket)
                AND (CAST(:correlation AS uuid) IS NULL OR t.correlation_id = :correlation)
        """, {"org": principal.actor.organization_id, "ticket": ticket_id, "correlation": correlation_id},
                        "t.created_at", dict)


def message_scope(principal):
    return "AND t.audience = 'public'" if principal.actor.role == "employee" else ""


MESSAGE_SQL = """SELECT t.id, t.audience, t.body, t.created_at, t.wait_id, t.advanced_wait, u.display_name AS author_display_name
    FROM ticket_messages t JOIN users u ON u.id = t.author_id WHERE t.ticket_id = :ticket"""


def message_projection(row):
    return dict(row, citations=[])


@router.get("/{id}/messages")
def messages(id: UUID, request: Request, page: Annotated[Page, Query()]):
    with authorized(request) as (db, principal):
        ticket(db, principal, id)
        return paginate(db, page, [principal.model_dump(mode="json"), id],
                        MESSAGE_SQL + " " + message_scope(principal), {"ticket": id},
                        "t.created_at", message_projection)


@router.post("/{id}/messages", status_code=201)
def add_message(id: UUID, payload: Message, request: Request, key: Key):
    with authorized(request, write=True) as (db, principal):
        row = ticket(db, principal, id, lock=True)
        if principal.actor.role == "employee" and payload.audience != "public":
            forbidden()
        wait = None
        staff_suggestion = False
        if payload.wait_id is not None:
            wait = lookup(db, id, payload.wait_id)
            if wait is None:
                missing()
            if principal.actor.role == "engineer":
                run = investigation_run(db, row)
                if (not run or run["id"] != wait["run_id"] or wait["kind"] != "clarification"
                        or row["queue_id"] is None or not principal.allows("queue.read", row["queue_id"])):
                    missing()
                if payload.audience != "internal":
                    forbidden()
                staff_suggestion = True
            elif principal.actor.role != "employee":
                missing()
        if (payload.confirmed is not None) != (wait is not None and wait["kind"] == "confirmation"):
            fail(422, "invalid_confirmation", "Select whether the cited steps resolved the issue.")
        command = command_params(principal, "message", key, payload, id)
        previous = replay(db, command)
        if previous:
            message_id = previous["resource_id"]
        else:
            if staff_suggestion and (wait["outcome"] is not None or execute(
                db, "SELECT clock_timestamp() >= :deadline", deadline=wait["deadline"],
            ).scalar()):
                conflict("This investigation is no longer waiting for a suggestion.")
            advanced = wait is not None and settle(
                db, row, wait, actor=principal.actor.id, correlation=UUID(request.state.request_id),
                confirmed=payload.confirmed,
            )
            if staff_suggestion and not advanced:
                conflict("This investigation is no longer waiting for a suggestion.")
            if wait is not None:
                row = ticket(db, principal, id)
            message_id = uuid4()
            db.execute(insert(TicketMessage), dict(
                id=message_id, organization_id=command["org"], ticket_id=id,
                author_id=command["actor"], audience=payload.audience, body=payload.body,
                wait_id=payload.wait_id, advanced_wait=advanced, engineer_suggestion=staff_suggestion,
            ))
            # Internal notes do not change timestamps shown to employees.
            if payload.audience == "public":
                execute(db, "UPDATE tickets SET updated_at = clock_timestamp() WHERE id = :id", id=id)
            record(db, request, principal, row, "message_added", resource=message_id)
            remember(db, command, id, message_id)
        return message_projection(execute(db, MESSAGE_SQL + " " + message_scope(principal)
                                          + " AND t.id = :id", id=message_id, ticket=id).mappings().one())


def update(db: Connection, row, changes):
    return db.execute(sql_update(Ticket).where(Ticket.id == row["id"]).values(
        **changes, updated_at=func.clock_timestamp(), row_version=Ticket.row_version + 1,
    ).returning(Ticket.__table__)).mappings().one()


def fence(db, row, reason, request, principal):
    wait_id = execute(db, "SELECT id FROM human_waits WHERE ticket_id = :id AND outcome IS NULL",
                      id=row["id"]).scalar()
    if wait_id:
        settle(db, row, lookup(db, row["id"], wait_id), invalidating=True,
               actor=principal.actor.id, correlation=UUID(request.state.request_id))
    execute(db, """UPDATE jobs SET state = 'cancelled', fence = fence + 1, lease_owner = NULL, lease_expires_at = NULL
        WHERE ticket_id = :id AND state IN ('queued','retry_scheduled','running')""", id=row["id"])
    execute(db, """UPDATE workflow_runs SET state = 'cancelled', terminal_reason = :reason
        WHERE ticket_id = :id AND state IN ('active', 'waiting_for_clarification', 'waiting_for_confirmation')""", id=row["id"], reason=reason)


def reopen_queue(db, row, organization):
    current = execute(db, """SELECT q.id FROM queues q WHERE q.organization_id = :org AND q.id = :queue
        AND EXISTS (
            SELECT 1 FROM grants g JOIN users u ON u.id = g.user_id
            WHERE g.organization_id = q.organization_id AND g.queue_id = q.id
              AND g.capability = 'queue.read' AND g.revoked_at IS NULL
              AND g.valid_from <= now() AND (g.expires_at IS NULL OR g.expires_at > now())
              AND u.active AND u.role = 'engineer'
        )""", org=organization, queue=row["queue_id"]).scalar()
    if current:
        return current
    fallback = execute(db, "SELECT id FROM queues WHERE organization_id = :org AND slug = 'manual-triage'",
                       org=organization).scalar()
    if fallback is None:
        conflict("Manual Triage must be configured before reopening this ticket.")
    return fallback


def authorize_action(principal, row, operation, payload):
    employee = principal.actor.role == "employee"
    if employee and operation not in ("cancel", "reopen"):
        forbidden()
    if operation == "assign" and not (
        principal.allows("queue.assign", payload.queue_id) and principal.allows("queue.read", payload.queue_id)
    ):
        forbidden()
    if operation == "triage_override" and row["queue_id"] is None:
        forbidden()


def mutate(request, id, payload, key, operation):
    with authorized(request, write=True) as (db, principal):
        row = ticket(db, principal, id, lock=True)
        authorize_action(principal, row, operation, payload)
        if payload.expected_version is None:
            fail(428, "precondition_required", "Supply the ticket version.")
        command = command_params(principal, operation, key, payload, id)
        if replay(db, command):
            return project(db, row, principal)
        if payload.expected_version != row["row_version"]:
            conflict("The ticket changed. Refresh and review the latest version.")
        if operation not in actions(row, principal):
            conflict("This action is unavailable in the current ticket state.")
        if operation != "resolve" and getattr(payload, "verified_root_cause", None):
            fail(422, "invalid_outcome", "Only a resolution can include a verified root cause.")
        changes = {"status": row["status"]}
        if operation == "assign":
            if payload.assignee_id and not execute(db, """SELECT 1 FROM users u JOIN grants g
                ON g.organization_id = u.organization_id AND g.user_id = u.id
                WHERE u.id = :assignee AND u.organization_id = :org AND u.active AND u.role = 'engineer'
                AND g.queue_id = :queue AND g.capability = 'queue.read' AND g.revoked_at IS NULL
                AND g.valid_from <= now() AND (g.expires_at IS NULL OR g.expires_at > now())""",
                    **command, assignee=payload.assignee_id, queue=payload.queue_id).scalar():
                fail(422, "invalid_assignee", "Select an active engineer with destination queue access.")
            changes.update(queue_id=payload.queue_id, assignee_id=payload.assignee_id, status="in_progress")
        elif operation == "triage_override":
            priority = MATRIX[payload.verified_impact][payload.verified_urgency]
            if payload.effective_priority != priority:
                fail(422, "invalid_priority", "Priority must match verified impact and urgency.")
            changes.update(category=payload.category, verified_impact=payload.verified_impact,
                           verified_urgency=payload.verified_urgency, effective_priority=priority,
                           routing_policy_version="1.3", urgent_review=False, status="in_progress")
        else:
            changes["status"] = {"resolve": "resolved", "close": "closed",
                                 "cancel": "cancelled", "reopen": "in_progress"}[operation]
            if (operation == "resolve") != (payload.outcome is not None):
                fail(422, "invalid_outcome", "Supply a public outcome only when resolving a ticket.")
        if operation == "reopen":
            queue = reopen_queue(db, row, command["org"])
            if queue != row["queue_id"]:
                changes.update(queue_id=queue, assignee_id=None)
        if operation in ("assign", "close", "cancel", "reopen"):
            changes["generation"] = row["generation"] + 1
            fence(db, row, operation, request, principal)
        updated = update(db, row, changes)
        kind = {"assign": "assigned", "triage_override": "triage_overridden"}.get(operation, operation)
        event = record(db, request, principal, updated, kind, previous=row["status"], reason=payload.reason)
        if operation == "assign" or "queue_id" in changes:
            execute(db, """INSERT INTO ticket_assignments
                (event_id, organization_id, source_queue_id, queue_id, assignee_id)
                VALUES (:event, :org, :source, :queue, :assignee)""", **command,
                    event=event, source=row["queue_id"], queue=updated["queue_id"], assignee=updated["assignee_id"])
        if operation == "triage_override":
            execute(db, """INSERT INTO triage_decisions
                (event_id, routing_policy_version, category, verified_impact, verified_urgency, effective_priority)
                VALUES (:event, :routing_policy_version, :category, :verified_impact, :verified_urgency, :effective_priority)""",
                    **changes, event=event)
        if operation == "resolve":
            execute(db, "INSERT INTO ticket_outcomes (event_id, outcome) VALUES (:event, :outcome)",
                    event=event, outcome=payload.outcome)
            if updated["queue_id"] is not None:
                execute(db, """INSERT INTO knowledge_cases
                    (event_id,organization_id,ticket_id,queue_id,verified_root_cause)
                    VALUES (:event,:org,:ticket,:queue,:root)""", event=event, org=command["org"],
                    ticket=id, queue=updated["queue_id"], root=payload.verified_root_cause)
        if operation == "reopen":
            execute(db, "UPDATE knowledge_cases SET outcome='reopened', lease=NULL WHERE ticket_id=:ticket",
                    ticket=id)
            execute(db, """UPDATE evidence_documents SET current=false, revoked_at=now()
                WHERE organization_id=:org AND source_id=:source AND revoked_at IS NULL""",
                    org=command["org"], source=f"case-{id.hex}")
        remember(db, command, id, id)
        return project(db, updated, principal)


@router.post("/{id}/assign")
def assign(id: UUID, payload: Assignment, request: Request, key: Key):
    return mutate(request, id, payload, key, "assign")


@router.post("/{id}/triage-override")
def triage(id: UUID, payload: Triage, request: Request, key: Key):
    return mutate(request, id, payload, key, "triage_override")


@router.post("/{id}/transitions")
def transition(id: UUID, payload: Transition, request: Request, key: Key):
    return mutate(request, id, payload, key, payload.action)
