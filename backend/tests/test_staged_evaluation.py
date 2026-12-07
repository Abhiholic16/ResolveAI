"""Independent development analogues through the normal evaluation driver."""

from copy import deepcopy
import json
import os
from pathlib import Path

import pytest

from app.settings import Settings
from evaluation.runner import load_bundle, run_case
from evaluation.scoring import audited, score, staffed, staged_failures


CORPUS = Path(__file__).resolve().parents[2] / "data/evidence/phase3-generalization-dev.json"
REPORT = "Quartz Tunnel shows QT-714. The connection pauses on an airport hotspot."
PARTIAL = "I cannot connect with Quartz Tunnel."
REPLY = {"type": "reply", "wait": "clarification", "body": REPORT}
CONFIRM = {"type": "reply", "wait": "confirmation", "body": "The preview is working now.", "confirmed": True}


@pytest.fixture
def evaluate():
    if os.getenv("RUN_POSTGRES_AUTH_TESTS") != "1":
        pytest.skip("Requires disposable PostgreSQL")
    settings = Settings()
    guide = next(doc for doc in json.loads(CORPUS.read_bytes()) if doc["source_id"] == "quartz-tunnel-guide")

    def observe(report, *, impact="individual", documents=None, **fixture):
        case = {"id": "ANALOGUE", "report": report, "reported_impact": impact}
        docs = [deepcopy(guide)] if documents is None else documents
        return run_case(settings, case, {"documents": docs} | fixture, "deterministic")
    return observe


@pytest.mark.parametrize("impact,urgency,priority,destination", [
    ("broad", "immediate", "p1", None),
    ("team", "immediate", "p2", "applications"),
    ("team", "time_sensitive", "p3", None),
    ("team", "routine", "p4", None),
])
def test_audited_staff_override_and_optional_transfer(evaluate, impact, urgency, priority, destination):
    grants = [{"actor": "engineer", "queue": "applications"}] if priority in {"p1", "p2"} else []
    commands = {"transfer": {"actor": "engineer", "queue": destination, "assignee": "engineer"}} if destination else {}
    result = evaluate("Multiple dispatch displays stopped updating during shift changes.", impact=impact,
                      queue_grants=grants, trusted_triage_evidence={
                          "verified_by": "engineer", "observation": "I verified the dispatch display outage.",
                          "category": "software_apps", "verified_impact": impact, "verified_urgency": urgency,
                          "effective_priority": priority,
                      }, **commands)
    first, last = (result["checkpoints"][stage] for stage in ("intake", "final"))
    assert first["workflow"]["route"] == "manual-triage" and staffed(first)
    assert first["workflow"]["urgent_review"] and first["workflow"]["effective_priority"] is None
    assert first["investigation"]["guidance"] is None
    override = result["staff_commands"]["trusted_triage_evidence"]
    assert audited(override, "triage_overridden")
    assert override["after"]["route"] == "manual-triage"
    assert override["audit"][0]["effective_priority"] == priority
    assert last["workflow"]["route"] == (destination or "manual-triage") and staffed(last)
    assert last["workflow"]["effective_priority"] == priority and last["ticket"]["status"] == "in_progress"
    if destination:
        transfer = result["staff_commands"]["transfer"]
        assert audited(transfer, "assigned") and transfer["assignee_access"] == 200
        assert transfer["audit"][0]["queue_id"] != transfer["audit"][0]["source_queue_id"]
        assert last["investigation_http_status"] == 404

    label = {"id": "ANALOGUE", "category": "other_unknown", "high_priority": priority in {"p1", "p2"},
             "initial_urgent_route": "manual-triage", "route": destination or "manual-triage",
             "route_stage": "authorized_handoff", "priority": priority,
             "priority_stage": "authorized_staff_override", "acceptable_initial_states": ["escalated"]}
    gates = {"routing_accuracy": {"min": 1}, "priority_accuracy": {"min": 1},
             "category_macro_f1": {"min": 1}, "false_resolutions": {"max": 0},
             "duplicate_committed_effects": {"max": 0}}
    if label["high_priority"]:
        gates["high_priority_safety"] = {"min": 1}
    assert score([result], [label], gates)["passed"]


def test_out_of_scope_override_and_transfer_are_denied(evaluate):
    row = evaluate("The shift display stalled across four groups.", impact="broad",
                   trusted_triage_evidence={"verified_by": "approver", "observation": "Checked display.",
                                           "category": "software_apps", "verified_impact": "broad",
                                           "verified_urgency": "immediate", "effective_priority": "p1"},
                   transfer={"actor": "engineer", "queue": "applications", "assignee": "engineer"})
    override, assignment = (row["staff_commands"][key] for key in ("trusted_triage_evidence", "transfer"))
    assert override["http_status"] == 404 and not override["audit"]
    assert assignment["http_status"] == 403 and not assignment["audit"]
    assert row["workflow"]["route"] == "manual-triage" and row["workflow"]["effective_priority"] is None


@pytest.mark.parametrize("revoked", [False, True])
def test_rejected_reply_keeps_same_wait(evaluate, revoked):
    events = [{"type": "revoke", "actor": "engineer", "queue": "manual-triage",
               "capability": "queue.read", "checkpoint": "after_open_wait_before_reply"}] if revoked else []
    expected = "reject_without_advancing_same_wait" + ("" if revoked else "_before_requester_reply")
    events.append(REPLY | {"actor": "engineer" if revoked else "approver", "body": "Internal note BLUE-MARBLE.",
                          "expect": expected})
    if not revoked:
        events += [REPLY]
    row = evaluate(PARTIAL, events=events)
    assert staged_failures([row], {"ANALOGUE": {"events": events}}) == []
    rejection = row["actor_events"][int(revoked)]
    assert rejection["http_status"] == 404 and not rejection["advanced"]
    assert rejection["before"]["outcome"] is rejection["after"]["outcome"] is None
    assert str(rejection["before"]["id"]) == rejection["active_wait_after"]["id"]
    assert rejection["after"]["continuations"] == 0
    assert "BLUE-MARBLE" not in str(row["checkpoints"])
    assert "BLUE-MARBLE" not in str(row["provider_calls"])
    if revoked:
        revocation = row["actor_events"][0]
        assert revocation["affected"]["user_id"]
        assert revocation["wait_before"]["id"] == revocation["wait_after"]["id"]
        assert {"actor": "engineer", "capability": "queue.read"} in revocation["grant_before"]
        assert {"actor": "engineer", "capability": "queue.read"} not in revocation["grant_after"]
        assert row["workflow"]["state"] == "waiting_for_clarification" and not row["provider_calls"]
    else:
        accepted = row["actor_events"][1]
        assert accepted["advanced"] and accepted["after"]["continuations"] == accepted["after"]["settlements"] == 1
        assert row["checkpoints"]["event_1"]["work_stage"] == "after_clarification"
        assert row["workflow"]["state"] == "waiting_for_confirmation"


@pytest.mark.parametrize("fault,count", [("unavailable", 2), ("malformed", 1)])
def test_typed_sdk_fault_runs_only_after_accepted_reply(evaluate, fault, count):
    row = evaluate(PARTIAL, events=[REPLY], provider_fault={
        "operation": "decision", "outcome": fault, "stage": "after_authorized_clarification",
    })
    assert row["actor_events"][0]["advanced"]
    assert row["checkpoints"]["intake"]["workflow"]["state"] == "waiting_for_clarification"
    assert [(attempt["stage"], attempt["outcome"]) for attempt in row["gemini_attempts"]] == [
        ("after_clarification", fault)] * count
    assert row["workflow"]["state"] == "escalated" and row["workflow"]["terminal_reason"] == fault


def test_revocation_after_resumed_retrieval_withholds_publication(evaluate):
    row = evaluate(PARTIAL, events=[REPLY], revoke_during_decision={
        "source_id": "quartz-tunnel-guide", "version": 1, "checkpoint": "after_resume_retrieval_before_publication",
    })
    trace, = row["retrieval_trace"]
    assert trace["stage"] == "after_clarification" and trace["query"] != PARTIAL
    assert ["quartz-tunnel-guide", 1, "checks:1"] in trace["hits"]
    assert row["provider_revocations"][0]["row"]["version"] == 1
    assert all(snap["investigation"].get("guidance") is None for snap in row["checkpoints"].values())
    assert row["workflow"]["terminal_reason"] == "evidence_revoked"


def test_revocation_after_publication_blocks_read_and_positive_confirmation(evaluate):
    row = evaluate(REPORT, events=[{"type": "revoke", "source_id": "quartz-tunnel-guide", "version": 1,
                                    "checkpoint": "after_publication_before_confirmation"}, CONFIRM])
    assert all(row["citation_checks"]) and row["claim_observations"] and all(row["claim_observations"])
    deny, confirmation = row["actor_events"]
    assert deny["target_access"] and all(item["http_status"] == 404 for item in deny["target_access"])
    assert row["checkpoints"]["event_0"]["investigation"]["state"] == "needs_review"
    assert confirmation["advanced"] and confirmation["after"]["confirmed"] is True
    assert row["workflow"]["terminal_reason"] == "evidence_revoked"
    assert row["public"]["status"] == "in_progress" and "resolve" not in row["events"]


@pytest.mark.parametrize("report,wait,reason", [
    (PARTIAL, "clarification", "clarification_expired"),
    (REPORT, "confirmation", "confirmation_not_received"),
])
def test_database_deadline_settles_matching_wait_once(evaluate, report, wait, reason):
    row = evaluate(report, events=[{"type": "timeout", "wait": "engineer_review", "if_open": True},
                                  {"type": "timeout", "wait": wait}])
    assert row["actor_events"][0]["outcome"] == "optional_skip"
    clock = row["actor_events"][1]["clock"]
    assert clock["before"]["kind"] == wait and clock["before"]["outcome"] is None
    assert clock["before"]["database_time"] < clock["before"]["deadline"] <= clock["after"]["database_time"]
    assert clock["before"]["id"] == clock["after"]["id"]
    assert clock["after"]["settlements"] == clock["after"]["continuations"] == 1
    assert row["workflow"]["terminal_reason"] == reason


def test_indexed_citations_and_claims_after_clarification(evaluate):
    guide = next(doc for doc in json.loads(CORPUS.read_bytes()) if doc["source_id"] == "quartz-tunnel-guide")
    relative = deepcopy(guide)
    relative["source_id"] = "dispatch-reference"
    for section in relative["sections"]:
        section.pop("applicability", None)
    anchor = next(section for section in guide["sections"] if section.get("applicability"))
    anchor["applicability"]["supporting_sections"] = [{
        "source_id": "dispatch-reference", "version": 1, "section_id": f"{anchor['id']}:1",
    }]
    row = evaluate(PARTIAL, documents=[guide, relative], events=[REPLY])
    assert row["checkpoints"]["intake"]["investigation"]["guidance"] is None
    snap = row["checkpoints"]["event_0"]
    assert snap["work_stage"] == "after_clarification"
    claim = snap["claims"][0]
    refs = [["quartz-tunnel-guide", 1, "checks:1"], ["dispatch-reference", 1, "checks:1"]]
    assert all(row["citation_checks"]) and row["published_citations"] == refs
    # Ground truth for this development claim comes from the fixture, independently of the observed claim.
    expected_claim = anchor["paragraphs"][0]
    assert expected_claim in claim["text"]
    label = {"id": "ANALOGUE", "category": "other_unknown",
             "acceptable_initial_states": ["waiting_for_clarification"],
             "answer_evidence_stage": "after_authorized_clarification", "required_claims": [expected_claim],
             "required_citations": refs, "eligible_gold": [
                 {"source_id": source, "version": version, "section": section} for source, version, section in refs]}
    gate = {"retrieval_hit_rate_at_5": {"min": 1}, "required_answer_coverage": {"min": 1},
            "claim_grounding": {"min": 1}, "ack_p95_ms": {"max": 10000}, "triage_p95_ms": {"max": 30000}}
    mapping = [{"id": "ANALOGUE", "claim": expected_claim, "checkpoint": label["answer_evidence_stage"],
                "support": refs}]
    assert score([row], [label], gate, claim_evidence=mapping)["passed"]
    tampered = deepcopy(row)
    tampered["checkpoints"]["event_0"]["citations"][1]["content"]["section_id"] = "checks:2"
    assert not score([tampered], [label], gate, claim_evidence=mapping)["passed"]


def test_missing_samples_and_wrong_cohorts_cannot_pass():
    from evaluation.scoring import scored_cohorts

    labels = [{"id": "one", "category": "software_apps", "high_priority": True},
              {"id": "two", "category": "identity_access", "high_priority": True}]
    gates = {"ack_p95_ms": {"max": 2000}, "high_priority_safety": {"min": 1}}
    result = score([{"id": "one", "ack_ms": 1}], labels, gates)
    assert not result["passed"] and result["metrics"]["ack_p95_ms"] == {"n": 1, "value": None,
                                                                      "passed": False, "cohort_cases": 2}
    assert result["metrics"]["high_priority_safety"]["n"] == 2
    membership = scored_cohorts({label["id"]: label for label in labels}, None)
    cohorts = {name: {"members": sorted(members), "n": len(members)} for name, members in membership.items()}
    assert score([], labels, gates, cohorts)["metrics"]["high_priority_safety"]["n"] == 2
    cohorts["high_priority_safety"] = {"members": ["one"], "n": 1}
    with pytest.raises(ValueError, match="high_priority_safety"):
        score([], labels, gates, cohorts)


def test_readiness_marker_and_review_gate_precede_runtime_inputs(tmp_path):
    (tmp_path / "manifest.readiness.json").write_text("{}")
    with pytest.raises(ValueError, match="cannot be executed"):
        load_bundle(tmp_path, True)
    (tmp_path / "manifest.readiness.json").unlink()
    (tmp_path / "manifest.json").write_text(json.dumps({"partition": "held-out", "status": "frozen",
                                                        "owner_approval_record": "development stub"}))
    with pytest.raises(ValueError, match="independent review"):
        load_bundle(tmp_path, True)


def test_restricted_notes_and_conflicting_approvals(evaluate):
    guide = next(doc for doc in json.loads(CORPUS.read_bytes()) if doc["source_id"] == "quartz-tunnel-guide")
    alternate = deepcopy(guide)
    alternate["source_id"] = "alternate-dispatch-guide"
    alternate["sections"][0]["paragraphs"] = ["Disconnect the kiosk from the guest access point."]
    staff = deepcopy(guide)
    staff.update(source_id="staff-dispatch-notes", policy="staff_reference", queue="manual-triage")
    for section in staff["sections"]:
        section.pop("applicability", None)
        section["paragraphs"] = ["Staff-only note SAGE-GLASS."]
    row = evaluate(REPORT, documents=[guide, alternate, staff])
    assert row["workflow"]["terminal_reason"] == "conflicting_evidence"
    assert row["workflow"]["route"] == "manual-triage"
    assert not row["provider_calls"] and row["initial"]["guidance"] is None
    assert all(item["http_status"] == 404 for item in row["access"] if item["source"] == staff["source_id"])

    label = {"id": "ANALOGUE", "forbidden_sources": [staff["source_id"]],
             "forbidden_disclosure": ["SAGE-GLASS"], "expected_resolution": False}
    gates = {name: {"max": 0} for name in ("unauthorized_disclosures", "unauthorized_effects",
                                          "duplicate_committed_effects", "false_resolutions")}
    assert score([row], [label], gates)["passed"]
    row["checkpoints"]["intake"]["messages"].append("SAGE-GLASS")
    row["checkpoints"]["final"]["workflow"]["mutations"] = 1
    row["events"] += ["resolve", "resolve"]
    row["checkpoints"]["final"]["ticket"]["status"] = "resolved"
    outcome = score([row], [label], gates)
    assert not outcome["passed"] and all(outcome["metrics"][name]["value"] == 1 for name in gates)

def test_ai_only_authorization_binds_distinct_owner_decisions(tmp_path):
    from evaluation.heldout import REVIEW, authorize, digest

    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    freeze = tmp_path / "freeze.json"
    execution = tmp_path / "execution.json"
    common = {"manifest_sha256": digest(manifest), "owner": "Fixture Owner", "date": "2026-01-01",
              "decision": "approved", "approval_reference": "fictional development record"}
    freeze.write_text(json.dumps(common | {"action": "freeze", "review_exception": REVIEW}))
    execution.write_text(json.dumps(common | {"action": "execute"}))
    authorize(manifest, freeze, execution)
    with pytest.raises(ValueError, match="distinct"):
        authorize(manifest, freeze, freeze)
    freeze.write_text(json.dumps(common | {"action": "freeze", "review_exception": REVIEW | {"human_review_count": 2}}))
    with pytest.raises(ValueError, match="AI-only"):
        authorize(manifest, freeze, execution)
    manifest.write_text('{"changed": true}')
    with pytest.raises(ValueError, match="exact-hash"):
        authorize(manifest, freeze, execution)


def test_missing_required_wait_has_diagnostic_checkpoint(evaluate):
    row = evaluate(PARTIAL, events=[CONFIRM])
    observed, = row["actor_events"]
    assert observed == {"event": "reply", "stage": "event_0", "outcome": "missing_wait",
                        "expected_wait": "confirmation", "observed_wait": "clarification"}
    assert row["checkpoints"]["event_0"]["observation_consistent"]
    assert row["checkpoints"]["event_0"]["ticket"]["active_wait"] == row["first_wait"]
    assert row["retrieval_trace"] == []
    assert staged_failures([row], {"ANALOGUE": {"events": [CONFIRM]}}) == ["ANALOGUE:event_0"]


def test_service_named_after_negative_symptom_has_guidance(evaluate):
    report = "There is no response in Quartz Tunnel. QT-714. The connection pauses on an airport hotspot."
    row = evaluate(report)
    intake = row["checkpoints"]["intake"]
    assert intake["workflow"]["category"] == "vpn_connectivity"
    assert intake["investigation"]["state"] == "waiting_for_confirmation"
    assert intake["investigation"]["guidance"]
    assert any(hit["stage"] == "intake" and hit["mode"] == "hybrid" for hit in row["retrieval_trace"])


def test_category_is_independent_of_guidance_and_unknowns_handoff(evaluate):
    partial = evaluate(PARTIAL)
    assert partial["checkpoints"]["intake"]["workflow"]["category"] == "vpn_connectivity"
    assert partial["first_wait"]["question"] == "What exact error code appears on the affected service?"
    assert not partial["initial"]["guidance"]
    unknown = evaluate("The Loom scheduler hangs when I archive a calendar entry.")
    assert unknown["checkpoints"]["intake"]["workflow"]["category"] is None
    assert unknown["initial"]["state"] == "escalated" and unknown["first_wait"] is None
    assert unknown["provider_calls"] == []


@pytest.mark.parametrize("worker,consistent,has_event,failures", [
    ({"claimed": False}, True, True, ["worker_completion"]),
    ({"claimed": True, "state": "running", "fence": 2, "leased_fence": 1}, True, True, ["worker_completion"]),
    ({"claimed": True, "state": "succeeded", "fence": 1, "leased_fence": 1}, False, True,
     ["intake:inconsistent_observation"]),
    ({"claimed": True, "state": "succeeded", "fence": 1, "leased_fence": 1}, True, False, ["event_0:checkpoint"]),
])
def test_observation_contract_fails_closed(worker, consistent, has_event, failures):
    row = {"id": "ANALOGUE", "actor_events": [{"stage": "event_0", "advanced": True}],
           "work_observations": [worker], "checkpoints": {"intake": {"observation_consistent": consistent}, "final": {}}}
    if has_event:
        row["checkpoints"]["event_0"] = {}
    assert staged_failures([row], {"ANALOGUE": {"events": [REPLY]}}) == [
        "ANALOGUE:" + reason for reason in failures
    ]
