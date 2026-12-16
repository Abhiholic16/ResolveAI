"""Provider-backed investigation with knowledge-owned approvals."""

import json
import re
from time import monotonic
from uuid import uuid5

from sqlalchemy import text
from pydantic import BaseModel, ConfigDict
from typing import Literal

from app.ai_provider import ProviderError, SyntheticText
from app.applicability import (
    CODE, UNSAFE_CONTEXT, asserted, conflicting_reports, matching_approvals, named_approvals, next_fact_question,
    reviewed_approvals, service_approvals, service_family, supporting_evidence, tokens, withdrawn_approvals,
)
from app.evidence import Citation, EvidenceScope, read_citation, search
from app.human_waits import _event, open_wait
from app.intake_classification import (
    CATEGORY_ROUTES, SEMANTIC_INTAKE_PROMPT, SemanticIntake, requests_human,
    arbitrate, history_matches, local_signal, record_category,
)


MAX_CLARIFICATIONS = 5
MAX_KNOWLEDGE_READS = 6
UNFAMILIAR_SERVICE_QUESTION = (
    "What error message or status do you see, and at which step does it appear? "
    "Leave out passwords, sign-in codes, and personal information."
)
URGENT_PHRASES = ("critical incident", "p1 outage", "p2 outage", "company-wide outage")
DIAGNOSTIC_QUESTIONS = {
    "failure": UNFAMILIAR_SERVICE_QUESTION,
    "history": "Did this work before? If so, when did you first notice the problem?",
    "change": "Did anything change shortly before the problem started?",
    "scope": "Are other employees seeing the same issue, as far as you know?",
}


class DiagnosticChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Literal["failure", "history", "change", "scope", "handoff"]


def requester_scope(ticket):
    return EvidenceScope(ticket["organization_id"], ticket["requester_id"], "employee")


def current_ticket(db, lease):
    return db.execute(text("SELECT * FROM tickets WHERE id = :ticket"), lease.params).mappings().one()


def read_guidance(db, ticket, attempt):
    if attempt is None or attempt["chunk_id"] is None:
        return None
    scope = requester_scope(ticket)
    citation = Citation(attempt["source_id"], attempt["version"], attempt["chunk_id"])
    row = read_citation(db, scope, citation)
    if row is None:
        return None
    if not row.payload.get("applicability"):
        # Preserve historical display for already resolved pre-metadata runs.
        return row if ticket["status"] in ("resolved", "closed") else None
    reports = investigation_reports(db, ticket, attempt["run_id"])
    return row if approval_still_current(db, scope, citation, reports) else None


def attempt_for(db, run_id):
    return db.execute(text("SELECT * FROM investigation_attempts WHERE run_id = :run"),
                      {"run": run_id}).mappings().one_or_none()


def continuation_wait(db, lease):
    return db.execute(text("""
        SELECT w.* FROM human_waits w JOIN jobs j ON j.event_id = w.terminal_event_id
        WHERE j.id = :job AND w.run_id = :run
    """), lease.params).mappings().one()


def record_step(db, lease, step, sequence, outcome, question=None):
    db.execute(text("""
        INSERT INTO step_executions (run_id, step_key, sequence, outcome, next_node, question)
        VALUES (:run, :step, :sequence, :outcome, '__end__', :question)
    """), lease.params | dict(step=step, sequence=sequence, outcome=outcome, question=question))
    db.execute(text("UPDATE workflow_runs SET node_visits = node_visits + 1 WHERE id = :run"), lease.params)


def clarification_reply(db, ticket, wait_id):
    reply = db.scalar(text("""
        SELECT m.body FROM ticket_messages m
        JOIN users u ON u.id = m.author_id AND u.organization_id = m.organization_id
        WHERE m.wait_id = :wait AND m.ticket_id = :ticket AND m.advanced_wait AND u.active
          AND ((m.author_id = :requester AND m.audience = 'public') OR
            (m.engineer_suggestion AND m.audience = 'internal' AND u.role = 'engineer' AND EXISTS (
                SELECT 1 FROM grants g WHERE g.user_id = u.id AND g.organization_id = u.organization_id
                  AND g.queue_id = :queue AND g.capability = 'queue.read'
                  AND g.revoked_at IS NULL AND g.valid_from <= statement_timestamp()
                  AND (g.expires_at IS NULL OR g.expires_at > statement_timestamp())
            )))
    """), {"wait": wait_id, "ticket": ticket["id"], "requester": ticket["requester_id"],
           "queue": ticket["queue_id"]})
    return reply

def investigation_reports(db, ticket, run_id):
    wait_ids = db.scalars(text("""
        SELECT id FROM human_waits WHERE run_id = :run AND kind = 'clarification'
            AND outcome = 'reply' ORDER BY round_number
    """), {"run": run_id}).all()
    replies = [clarification_reply(db, ticket, wait_id) for wait_id in wait_ids]
    return [ticket["description"], *replies] if all(replies) else []


def investigation_step(sequence):
    if sequence == 2:
        return "investigate"
    return "investigate_reply" if sequence == 3 else f"investigate_reply_{sequence}"


def urgent_report(ticket, reports):
    return (ticket["reported_impact"] != "individual" or ticket["urgent_review"]
            or ticket["effective_priority"] in {"p1", "p2"}
            or any(asserted(phrase, reports) for phrase in URGENT_PHRASES))


def plan_investigation(reviewed, reports, asked, *, unfamiliar_service_diagnostics=False):
    """Use current approved candidates to choose at most one new question."""
    visible = named_approvals(reviewed, reports)
    services = {tokens(policy.service[0]) for _, policy in visible}
    if len(services) > 1 or conflicting_reports((policy for _, policy in visible), reports):
        return None, None, "conflicting_evidence"
    matches = matching_approvals(visible, reports)
    applicable = [match for match in matches if not match.missing]
    if len(applicable) > 1:
        return None, None, "conflicting_evidence"
    family, family_question = service_family(reviewed, reports) if not visible else (None, None)
    categories = {CATEGORY_ROUTES[row.category][0] for row, _ in visible}
    category = next(iter(categories)) if len(categories) == 1 else None
    if family:
        category = CATEGORY_ROUTES[family][0]
    if applicable:
        return category, None, "governed_action" if applicable[0].policy.risk == "governed" else None
    if len(reports) > 1:
        previous = named_approvals(reviewed, reports[:-1])
        before = [(match.row.id, match.missing) for match in matching_approvals(previous, reports[:-1])]
        after = [(match.row.id, match.missing) for match in matches]
        # Compare each snapshot against the same current KB version.
        if dict(before) == dict(after):
            if (
                unfamiliar_service_diagnostics and not visible and len(reports) == 2
                and family_question in asked and family_question
                and UNFAMILIAR_SERVICE_QUESTION not in asked
            ):
                return category, UNFAMILIAR_SERVICE_QUESTION, None
            return category, None, "no_progress"
    question = family_question or next_fact_question(matches, asked)
    if not question or question in asked:
        return category, None, "report_unverified"
    return category, question, None


def withdrawn_while_waiting(db, lease, ticket, reports):
    if lease.kind != "continuation":
        return False
    wait = continuation_wait(db, lease)
    if wait["kind"] != "clarification" or wait["outcome"] != "reply":
        return False
    prior_reports = reports[:-1]
    withdrawn = withdrawn_approvals(db, requester_scope(ticket), wait["opened_at"])
    return bool(matching_approvals(named_approvals(withdrawn, prior_reports), prior_reports))


def reserve_investigation(store, lease, sequence):
    with store.fenced(lease, lock_policy=True) as db:
        ticket = current_ticket(db, lease)
        if store.watermark(db, lease) == sequence:
            return ticket, "committed"
        if attempt_for(db, lease.run):
            return ticket, "interrupted"
        if lease.kind == "continuation" and continuation_wait(db, lease)["outcome"] == "timeout":
            record_step(db, lease, investigation_step(sequence), sequence, "manual_handoff")
            return ticket, "committed"

        reports = investigation_reports(db, ticket, lease.run)
        semantic = db.execute(text("""
            SELECT semantic_intake_attempted, semantic_human_requested FROM workflow_runs WHERE id=:run
        """), lease.params).one()
        reviewed = None
        if sequence == 2:
            prior = db.scalar(text("SELECT classification_log FROM workflow_runs WHERE id=:run"), lease.params)
            if not prior:
                reviewed = list(reviewed_approvals(db, requester_scope(ticket)))
                local = local_signal(reviewed, reports or [ticket["description"]])
                record_category(db, lease, sequence, local, local)
        reason = None
        if urgent_report(ticket, reports):
            reason = "impact_unverified"
            db.execute(text("UPDATE tickets SET urgent_review = true WHERE id = :ticket AND NOT urgent_review"),
                       lease.params)
        elif semantic.semantic_human_requested or any(requests_human(report) for report in reports):
            reason = "human_requested"
        elif not reports:
            reason = "report_unverified"
        else:
            read_number = db.scalar(text("""
                UPDATE workflow_runs SET diagnostic_reads = diagnostic_reads + 1
                WHERE id = :run AND diagnostic_reads < :limit RETURNING diagnostic_reads
            """), lease.params | {"limit": MAX_KNOWLEDGE_READS})
            if read_number is None:
                reason = "retrieval_limit"
            else:
                if reviewed is None:
                    reviewed = list(reviewed_approvals(db, requester_scope(ticket)))
                if sequence > 2 and len(reports) > 1:
                    local = local_signal(reviewed, reports)
                    if (local.category and local.category != ticket["category"]
                            and (not ticket["category"] or local.strength == "strong")):
                        record_category(db, lease, sequence, local, local)
                asked = set(db.scalars(text("""
                    SELECT question FROM step_executions WHERE run_id = :run AND question IS NOT NULL
                """), lease.params))
                if sequence > 2 and not asked:
                    # A pre-upgrade first wait has no persisted question.
                    _, question, _ = plan_investigation(reviewed, reports[:1], set())
                    asked.add(question)
                _, question, reason = plan_investigation(
                    reviewed, reports, asked,
                    unfamiliar_service_diagnostics=store.unfamiliar_service_diagnostics,
                )
                if withdrawn_while_waiting(db, lease, ticket, reports):
                    question, reason = None, "evidence_revoked_before_guidance"
                if reason in {"no_progress", "report_unverified"} and (
                    store.unfamiliar_service_diagnostics and len(reports) > 1
                    and sequence <= MAX_CLARIFICATIONS + 1
                    and not named_approvals(reviewed, reports)
                    and not UNSAFE_CONTEXT.search(" ".join(reports))
                ):
                    # Only fixed question choices and presence flags can cross the provider boundary.
                    ticket = dict(ticket, diagnostic_choices=[
                        key for key, prompt in DIAGNOSTIC_QUESTIONS.items() if prompt not in asked
                    ])
                if question and sequence <= MAX_CLARIFICATIONS + 1:
                    record_step(db, lease, investigation_step(sequence), sequence, "clarification", question)
                    return ticket, "committed"
                if question:
                    reason = "clarification_limit"

        ticket = dict(ticket, reports=reports, stop_reason=reason)
        db.execute(text("INSERT INTO investigation_attempts (run_id, fence) VALUES (:run, :fence)"), lease.params)
        return ticket, "reserved"


def approved_candidate(store, lease, ticket, provider, embedding_model):
    if ticket["stop_reason"]:
        return None, ticket["stop_reason"], None
    scope = requester_scope(ticket)
    with store.fenced(lease, lock_policy=True) as db:
        visible = list(service_approvals(db, scope, ticket["reports"]))
        if (len({tokens(policy.service[0]) for _, policy in visible}) > 1
                or conflicting_reports((policy for _, policy in visible), ticket["reports"])):
            return None, "conflicting_evidence", None
        matches = matching_approvals(visible, ticket["reports"])
    applicable = [match for match in matches if not match.missing]
    if len(applicable) > 1:
        return None, "conflicting_evidence", None
    if not applicable:
        return None, "report_unverified", None
    match, = applicable
    if match.policy.risk == "governed":
        return None, "governed_action", None
    if provider is None:
        return None, "provider_unconfigured", None

    # Build the outbound report only from typed, reviewed public knowledge.
    # Neither employee prose nor internal suggestions cross the provider boundary.
    facts = [
        {"kind": fact.kind, "matched_values": [value for value in fact.alternatives
                                               if asserted(value, ticket["reports"])]}
        for fact in match.policy.required
    ]
    report = {"service": match.policy.service[0], "matched_applicability": facts}
    try:
        query = SyntheticText(" ".join([report["service"], *(v for fact in facts for v in fact["matched_values"])]))
        deadline = monotonic() + min(21, float(store.budget_remaining(lease)))
        embedding = provider.embed(query, deadline)
        with store.fenced(lease, lock_policy=True) as db:
            rows = search(db, scope, query.value, embedding=embedding, model=embedding_model)
            citation = Citation(match.row.source_id, match.row.version, match.row.id)
            row = next((row for row in rows if row.id == citation.chunk_id), None)
            if row is None:
                return None, "evidence_missing", None
            if not approval_still_current(db, scope, citation, investigation_reports(db, ticket, lease.run)):
                return None, "evidence_revoked", None
            support = supporting_evidence(db, scope, row)
            if support is None:
                return None, "evidence_revoked", None
            reserved = db.scalar(text("""
                UPDATE workflow_runs SET decision_calls = decision_calls + 1
                WHERE id = :run AND decision_calls < 6 RETURNING decision_calls
            """), lease.params)
            if reserved is None:
                return None, "decision_limit", None
        deadline = monotonic() + min(21, float(store.budget_remaining(lease)))
        evidence = [{"id": str(row.id), "category": row.category, "approved_risk": match.policy.risk,
                     "approved_procedure": row.body}]
        evidence.extend({"id": str(source.id), "required_support": source.body} for source in support)
        decision = provider.decide(SyntheticText(json.dumps({"report": report, "evidence": evidence})), deadline)
    except ProviderError as error:
        return None, error.code, None

    approved_ids = {row.id, *(source.id for source in support)}
    if decision.action != "suggest":
        return None, "model_abstained", decision.confidence
    if decision.missing_facts:
        return None, "decision_missing_facts", decision.confidence
    if decision.category != row.category:
        return None, "decision_category_mismatch", decision.confidence
    if set(decision.evidence_ids) != approved_ids or len(decision.evidence_ids) != len(approved_ids):
        return None, "decision_citation_mismatch", decision.confidence
    return citation, "applicable_procedure", decision.confidence


def approval_still_current(db, scope, citation, reports):
    visible = list(service_approvals(db, scope, reports))
    if (len({tokens(policy.service[0]) for _, policy in visible}) > 1
            or conflicting_reports((policy for _, policy in visible), reports)):
        return False
    matches = [match for match in matching_approvals(visible, reports) if not match.missing]
    return (len(matches) == 1 and matches[0].row.id == citation.chunk_id
            and supporting_evidence(db, scope, matches[0].row) is not None)


def choose_diagnostic(store, lease, provider, ticket):
    with store.fenced(lease, lock_policy=True) as db:
        reserved = db.scalar(text("""
            UPDATE workflow_runs SET decision_calls = decision_calls + 1
            WHERE id=:run AND decision_calls<6 RETURNING decision_calls
        """), lease.params)
    if reserved is None:
        return None
    report = " ".join(ticket["reports"])
    facts = {
        "available_questions": ticket["diagnostic_choices"],
        "has_error_code": bool(CODE.search(report)),
        "mentions_failure_stage": bool(re.search(r"\b(before|after|during|when)\b", report, re.I)),
        "mentions_prior_success": bool(re.search(r"\b(previously|used to|worked before)\b", report, re.I)),
        "mentions_other_people": bool(re.search(r"\b(coworkers?|colleagues?|others)\b", report, re.I)),
        "mentions_recent_change": bool(re.search(r"\b(changed|updated|installed)\b", report, re.I)),
        "clarification_replies": len(ticket["reports"]) - 1,
    }
    try:
        answer = provider.structured(
            "diagnostic_question", DiagnosticChoice,
            "Choose one available diagnostic question only if its answer would help staff "
            "investigate a low-impact unsupported service. Ask about a missing fact only. "
            "After two diagnostic replies prefer handoff unless a significant fact is missing. "
            "Never suggest a solution. Return handoff when further questions would not help.",
            SyntheticText(json.dumps(facts)), monotonic() + min(21, float(store.budget_remaining(lease))),
        )
    except ProviderError:
        return None
    return DIAGNOSTIC_QUESTIONS[answer.question] if answer.question in ticket["diagnostic_choices"] else None


def classify_synthetic_intake(store, lease, provider, embedding_model):
    # The synthetic-only flag keeps raw employee reports outside the normal
    # provider boundary. Mandatory local escalation never waits for Gemini.
    if not store.synthetic_semantic_intake or not hasattr(provider, "structured"):
        return
    with store.fenced(lease, lock_policy=True) as db:
        ticket = current_ticket(db, lease)
        report = ticket["description"]
        if (urgent_report(ticket, [report]) or requests_human(report) or UNSAFE_CONTEXT.search(report)
                or store.watermark(db, lease) >= 2):
            return
        if db.scalar(text("SELECT slug FROM organizations WHERE id=:org"),
                     {"org": ticket["organization_id"]}) != "resolveai-demo":
            return
        try:
            local = local_signal(list(reviewed_approvals(db, requester_scope(ticket))), [report])
            data = {"report": report}
            if local.category:
                data["local_domain_hint"] = local.category
            payload = SyntheticText(json.dumps(data))
        except ProviderError:
            return
        reserved = db.scalar(text("""
            UPDATE workflow_runs SET semantic_intake_attempted=true, decision_calls=decision_calls+1
            WHERE id=:run AND NOT semantic_intake_attempted AND decision_calls<6
            RETURNING semantic_intake_attempted
        """), lease.params)
        if not reserved:
            return
        has_history = local.strength != "strong" and history_matches(db, ticket, embedding_model)

    vector = None
    if has_history and store.budget_remaining(lease) > 21:
        try:
            vector = provider.embed(SyntheticText(report[:2500]), monotonic() + 10.5)
        except ProviderError:
            pass

    # The Gemini endpoint rejects transport deadlines shorter than ten seconds.
    # Fall back locally when the remaining workflow budget cannot accommodate one.
    budget = float(store.budget_remaining(lease))
    if budget < 10.5:
        return
    try:
        decision = provider.structured(
            "semantic_intake", SemanticIntake, SEMANTIC_INTAKE_PROMPT, payload,
            monotonic() + 10.5,
        )
    except ProviderError:
        decision = None
    with store.fenced(lease, lock_policy=True) as db:
        ticket = current_ticket(db, lease)
        matches = history_matches(db, ticket, embedding_model, vector) if vector is not None else []
        domains = {m["category"] for m in matches}
        history = next(iter(domains)) if len(domains) == 1 else "conflict" if domains else None
        model = decision.category if decision else None
        local = local_signal(list(reviewed_approvals(db, requester_scope(ticket))), [report])
        selected = arbitrate(local, history, model)
        record_category(db, lease, 2, selected, local, model, matches)
        db.execute(text("""
            UPDATE workflow_runs SET semantic_human_requested=:human WHERE id=:run
        """), lease.params | {"human": bool(decision and decision.employee_intent == "human_handoff")})


def investigate(store, lease, provider, embedding_model, sequence):
    if sequence == 2:
        classify_synthetic_intake(store, lease, provider, embedding_model)
    ticket, reserved = reserve_investigation(store, lease, sequence)
    if reserved == "committed":
        return sequence
    citation, reason, confidence = None, "provider_interrupted", None
    question = None
    if reserved == "reserved":
        citation, reason, confidence = approved_candidate(store, lease, ticket, provider, embedding_model)
        if ticket.get("diagnostic_choices") and hasattr(provider, "structured"):
            question = choose_diagnostic(store, lease, provider, ticket)
    with store.fenced(lease, lock_policy=True) as db:
        if question and withdrawn_while_waiting(db, lease, ticket, ticket["reports"]):
            question, reason = None, "evidence_revoked_before_guidance"
        if question:
            db.execute(text("DELETE FROM investigation_attempts WHERE run_id=:run"), lease.params)
            record_step(db, lease, investigation_step(sequence), sequence, "clarification", question)
            return sequence
        if citation is not None and not approval_still_current(
            db, requester_scope(ticket), citation, investigation_reports(db, ticket, lease.run),
        ):
            citation, reason = None, "evidence_revoked"
        outcome = "guidance" if citation else "manual_handoff"
        db.execute(text("""
            UPDATE investigation_attempts SET outcome = :outcome, reason = :reason, source_id = :source,
                version = :version, chunk_id = :chunk, confidence = :confidence WHERE run_id = :run
        """), lease.params | dict(outcome=outcome, reason=reason, confidence=confidence, source=citation.source_id if citation else None,
                                  version=citation.version if citation else None,
                                  chunk=citation.chunk_id if citation else None))
        record_step(db, lease, investigation_step(sequence), sequence, outcome)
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
                THEN urgent_review OR reported_impact IN ('broad', 'team') ELSE urgent_review END,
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
        latest = db.execute(text("""
            SELECT sequence, outcome FROM step_executions WHERE run_id = :run ORDER BY sequence DESC LIMIT 1
        """), lease.params).one()
        eligible = read_guidance(db, ticket, attempt)
        if latest.outcome == "clarification":
            route(db, lease, None)
            round_number = latest.sequence - 1
            name = "clarification" if round_number == 1 else f"clarification:{round_number}"
            open_wait(db, lease, uuid5(lease.run, name), round_number=round_number)
            return "waiting_for_clarification", None
        if latest.outcome == "guidance" and eligible:
            route(db, lease, eligible)
            open_wait(db, lease, uuid5(lease.run, "confirmation"), kind="confirmation")
            return "waiting_for_confirmation", None
        if latest.outcome == "confirmed" and eligible:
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
            wait = continuation_wait(db, lease)
            error = "confirmation_negative" if wait["confirmed"] is False else "confirmation_not_received"
        elif lease.kind == "continuation" and continuation_wait(db, lease)["outcome"] == "timeout":
            error = "clarification_expired"
        elif attempt:
            # A loss before publication is a no-progress handoff in the established
            # workflow contract. The attempt retains the specific withdrawal reason.
            reason = attempt["reason"]
            error = "no_progress" if reason == "evidence_revoked_before_guidance" else reason

    handoff(db, lease, ticket)
    return "escalated", error or "insufficient_evidence"
