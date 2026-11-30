"""Provider-backed investigation of reviewed fictional reports."""

from hashlib import sha256
import json
import re
from time import monotonic
from uuid import uuid5

from sqlalchemy import text

from app.ai_provider import ProviderError, SyntheticText
from app.evidence import Citation, EvidenceScope, read_citation, search
from app.human_waits import _event, open_wait


# Only exact, reviewed report values and approved procedures may reach Gemini.
REVIEWED_REPORTS = {
    'The Linden VPN app reports LV-104 before the sign-in screen on a new network.': (
        'linden-vpn-guide', 'connectivity',
        'd17729c7d3d0043530cf3791b0338c3da7060e71b1c674a92bc7874362ec907c',
    ),
    'Willow Sign-In displays WS-228 when an approval prompt has expired.': (
        'willow-sign-in-guide', 'identity_access',
        '4f410713c18e0c5be638f63571ca8a4db82d648a0df65345e2f54e12c1a3e817',
    ),
    'Juniper Mail displays JM-312 and no new messages arrive in its desktop window.': (
        'juniper-mail-guide', 'email_collaboration',
        '3baa729275f1d008b26c70636667b057b11e5fb4616cf601d2594949d962979c',
    ),
    'Cedar Sketch displays CS-417 while opening a project in read-only preview.': (
        'cedar-sketch-guide', 'software_apps',
        'c30df66a3a2a0b8c164500869bc5775e9b69f593fbbd4b60e1c02ab88dbd7326',
    ),
}


CATEGORY_ROUTES = {
    "connectivity": ("vpn_connectivity", "connectivity"),
    "identity_access": ("identity_access", "identity"),
    "email_collaboration": ("email_collaboration", "collaboration"),
    "software_apps": ("software_apps", "applications"),
}


def requester_scope(ticket):
    return EvidenceScope(ticket["organization_id"], ticket["requester_id"], "employee")


def current_ticket(db, lease):
    return db.execute(text("SELECT * FROM tickets WHERE id = :ticket"), lease.params).mappings().one()


def read_guidance(db, ticket, attempt):
    if attempt is None or attempt["chunk_id"] is None:
        return None
    return read_citation(db, requester_scope(ticket), Citation(
        attempt["source_id"], attempt["version"], attempt["chunk_id"],
    ))


def attempt_for(db, run_id):
    return db.execute(text("SELECT * FROM investigation_attempts WHERE run_id = :run"),
                      {"run": run_id}).mappings().one_or_none()


def continuation_wait(db, lease):
    return db.execute(text("""
        SELECT w.* FROM human_waits w JOIN jobs j ON j.event_id = w.terminal_event_id
        WHERE j.id = :job AND w.run_id = :run
    """), lease.params).mappings().one()


def record_step(db, lease, step, sequence, outcome):
    db.execute(text("""
        INSERT INTO step_executions (run_id, step_key, sequence, outcome, next_node)
        VALUES (:run, :step, :sequence, :outcome, '__end__')
    """), lease.params | dict(step=step, sequence=sequence, outcome=outcome))
    db.execute(text("UPDATE workflow_runs SET node_visits = node_visits + 1 WHERE id = :run"), lease.params)


def reserve_investigation(store, lease, sequence):
    with store.fenced(lease) as db:
        ticket = current_ticket(db, lease)
        if store.watermark(db, lease) == sequence:
            return ticket, "committed"
        if sequence == 2 and ticket["reported_impact"] == "individual" and ticket["description"] not in REVIEWED_REPORTS:
            record_step(db, lease, "investigate", sequence, "clarification")
            return ticket, "committed"
        if sequence == 3:
            wait = continuation_wait(db, lease)
            reply = db.scalar(text("""
                SELECT body FROM ticket_messages WHERE wait_id = :wait
                    AND author_id = :requester AND audience = 'public' AND advanced_wait
            """), {"wait": wait["id"], "requester": ticket["requester_id"]})
            original_codes = set(re.findall(r"\b[A-Z]{2,}-[0-9]+\b", ticket["description"].upper()))
            reply_codes = set(re.findall(r"\b[A-Z]{2,}-[0-9]+\b", (reply or "").upper()))
            ticket = dict(ticket, description=reply if original_codes <= reply_codes else None)
        inserted = db.scalar(text("""
            INSERT INTO investigation_attempts (run_id, fence) VALUES (:run, :fence)
            ON CONFLICT (run_id) DO NOTHING RETURNING run_id
        """), lease.params)
        return ticket, "reserved" if inserted else "interrupted"


def approved_candidate(store, lease, ticket, provider, embedding_model):
    reviewed = REVIEWED_REPORTS.get(ticket["description"])
    if ticket["reported_impact"] != "individual":
        return None, "impact_unverified"
    if reviewed is None:
        return None, "report_unverified"
    if provider is None:
        return None, "provider_unconfigured"
    source, category, approved_hash = reviewed
    scope = requester_scope(ticket)
    query = SyntheticText(ticket["description"])
    with store.fenced(lease, lock_policy=True) as db:
        active = db.scalar(text("""
            SELECT 1 FROM users WHERE id = :user AND organization_id = :organization
                AND active AND role = 'employee'
        """), lease.params | {"user": scope.user_id})
    if not active:
        return None, "requester_ineligible"
    try:
        deadline = monotonic() + min(21, float(store.budget_remaining(lease)))
        embedding = provider.embed(query, deadline)
        with store.fenced(lease, lock_policy=True) as db:
            rows = search(db, scope, query.value, embedding=embedding, model=embedding_model)
            approved = [
                row for row in rows
                if row.source_id == source and row.category == category and row.section_id == "procedure:1"
                and sha256(row.body.encode()).hexdigest() == approved_hash
            ]
            if len(approved) != 1:
                return None, "evidence_missing"
            row, = approved
            citation = Citation(row.source_id, row.version, row.id)
            if read_citation(db, scope, citation) is None:
                return None, "evidence_revoked"
            reserved = db.scalar(text("""
                UPDATE workflow_runs SET decision_calls = decision_calls + 1
                WHERE id = :run AND decision_calls < 6 RETURNING decision_calls
            """), lease.params)
            if reserved is None:
                return None, "decision_limit"
        deadline = monotonic() + min(21, float(store.budget_remaining(lease)))
        decision = provider.decide(SyntheticText(json.dumps({
            "report": query.value, "evidence": [{"id": str(row.id), "approved_procedure": row.body}],
        })), deadline)
    except ProviderError as error:
        return None, error.code

    if (decision.action != "suggest" or decision.category != category
            or decision.evidence_ids != [row.id] or decision.missing_facts):
        return None, "model_abstained"
    return citation, "applicable_procedure"


def investigate(store, lease, provider, embedding_model, sequence):
    ticket, reserved = reserve_investigation(store, lease, sequence)
    if reserved == "committed":
        return sequence
    citation, reason = None, "provider_interrupted"
    if reserved == "reserved":
        citation, reason = approved_candidate(store, lease, ticket, provider, embedding_model)
    with store.fenced(lease, lock_policy=True) as db:
        if citation is not None and read_citation(db, requester_scope(ticket), citation) is None:
            citation, reason = None, "evidence_revoked"
        outcome = "guidance" if citation else "manual_handoff"
        db.execute(text("""
            UPDATE investigation_attempts SET outcome = :outcome, reason = :reason, source_id = :source,
                version = :version, chunk_id = :chunk WHERE run_id = :run
        """), lease.params | dict(outcome=outcome, reason=reason, source=citation.source_id if citation else None,
                                  version=citation.version if citation else None,
                                  chunk=citation.chunk_id if citation else None))
        record_step(db, lease, "investigate" if sequence == 2 else "investigate_reply", sequence, outcome)
    return sequence


def confirm(store, lease, sequence):
    with store.fenced(lease, lock_policy=True) as db:
        if store.watermark(db, lease) == sequence:
            return sequence
        ticket = current_ticket(db, lease)
        wait = continuation_wait(db, lease)
        eligible = read_guidance(db, ticket, attempt_for(db, lease.run))
        outcome = "confirmed" if wait["confirmed"] and eligible else "manual_handoff"
        record_step(db, lease, "confirm_guidance", sequence, outcome)
    return sequence


def route(db, lease, evidence):
    category, preferred = CATEGORY_ROUTES[evidence.category] if evidence else (None, "manual-triage")
    db.execute(text("""
        UPDATE tickets SET queue_id = coalesce(queue_id, (
            SELECT q.id FROM queues q WHERE q.organization_id = :organization
                AND q.slug IN (:preferred, 'manual-triage')
                AND (q.slug = 'manual-triage' OR EXISTS (
                    SELECT 1 FROM grants g JOIN users u ON u.id = g.user_id AND u.organization_id = g.organization_id
                    WHERE g.queue_id = q.id AND g.organization_id = q.organization_id
                        AND g.capability = 'queue.read' AND g.revoked_at IS NULL AND u.active AND u.role = 'engineer'
                        AND g.valid_from <= statement_timestamp()
                        AND (g.expires_at IS NULL OR g.expires_at > statement_timestamp())
                ))
            ORDER BY (q.slug = :preferred) DESC LIMIT 1
        )), category = coalesce(category, :category),
            urgent_review = CASE WHEN routing_policy_version IS NULL
                THEN reported_impact IN ('broad', 'team') ELSE urgent_review END,
            routing_policy_version = coalesce(routing_policy_version, '1.3')
        WHERE id = :ticket
    """), lease.params | {"category": category, "preferred": preferred})


def handoff(db, lease, ticket):
    route(db, lease, None)
    _event(db, ticket, lease.run, lease.run, None, "investigation_escalated", "in_progress", None)


def finish_investigation(db, lease, error):
    ticket = current_ticket(db, lease)
    if ticket["status"] in ("resolved", "closed", "cancelled"):
        return "cancelled", "manual_disposition"
    attempt = attempt_for(db, lease.run)
    if error is None:
        latest = db.scalar(text("""
            SELECT outcome FROM step_executions WHERE run_id = :run ORDER BY sequence DESC LIMIT 1
        """), lease.params)
        eligible = read_guidance(db, ticket, attempt)
        if latest == "clarification":
            open_wait(db, lease, uuid5(lease.run, "clarification"))
            return "waiting_for_clarification", None
        if latest == "guidance" and eligible:
            route(db, lease, eligible)
            open_wait(db, lease, uuid5(lease.run, "confirmation"), kind="confirmation")
            return "waiting_for_confirmation", None
        if latest == "confirmed" and eligible:
            wait = continuation_wait(db, lease)
            if wait["confirmed"] is True:
                event = _event(db, ticket, lease.run, wait["id"], ticket["requester_id"], "resolve", "resolved", None)
                db.execute(text("""
                    INSERT INTO ticket_outcomes (event_id, outcome, source)
                    VALUES (:event, 'The employee confirmed the cited steps resolved the issue.', 'employee_confirmation')
                """), {"event": event})
                return "completed", "employee_confirmed"
        if attempt and attempt["chunk_id"] and eligible is None:
            error = "evidence_revoked"
        elif lease.kind == "continuation" and continuation_wait(db, lease)["kind"] == "confirmation":
            error = "confirmation_not_received"
        elif attempt:
            error = attempt["reason"]

    handoff(db, lease, ticket)
    return "escalated", error or "insufficient_evidence"
