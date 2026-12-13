"""Fresh ticket families for multi-round development and opt-in live Gemini verification."""

from copy import deepcopy
import json
import os

import pytest

from app.settings import Settings
from evaluation.runner import DeterministicProvider, run_case
from evaluation.scoring import staged_failures

FACTS = [
    ("error_code", "HT-812"),
    ("symptom", "thumbnail previews stay blank"),
    ("environment", "training mode"),
    ("device", "shared media kiosk"),
    ("account", "guest editor account"),
    ("prerequisite", "sample library is mounted"),
]
GUIDE = {
    "source_id": "heron-thumbnail-check",
    "version": 1,
    "title": "Heron Studio thumbnail preview check",
    "category": "software_apps",
    "kind": "kb",
    "policy": "self_help",
    "provenance": "reviewed-fictional",
    "sections": [{
        "id": "preview",
        "heading": "Preview cache status",
        "paragraphs": [
            "In Heron Studio, open Preview Status and inspect the cache status of the mounted sample library. "
            "Report whether the status says Ready. This check only reads the existing status."
        ],
        "applicability": {
            "service": ["Heron Studio"],
            "required": [{"kind": kind, "alternatives": [phrase]} for kind, phrase in FACTS],
            "risk": "read_only",
            "authority": "service_owner",
            "confirmation": "employee",
        },
    }],
}


def reply(body):
    return {"type": "reply", "wait": "clarification", "body": body}


@pytest.fixture(params=["deterministic", "live"])
def observe(request):
    if os.getenv("RUN_POSTGRES_AUTH_TESTS") != "1":
        pytest.skip("Requires disposable PostgreSQL")
    mode = request.param
    if mode == "live" and os.getenv("RESOLVEAI_PHASE3_LIVE") != "1":
        pytest.skip("Live Gemini development verification requires explicit opt-in")
    settings = Settings()
    if mode == "live" and (settings.postgres_db != "resolveai_eval_admin" or not settings.gemini_api_key):
        pytest.fail("Live development verification requires the disposable admin database and a Gemini credential")

    def run(report, events=(), *, impact="individual", documents=(GUIDE,)):
        fixture = {"documents": list(documents), "events": list(events)}
        case = {"id": "DEV-HERON", "report": report, "reported_impact": impact}
        result = run_case(settings, case, fixture, mode)
        assert not staged_failures([result], {case["id"]: fixture})
        return result

    return run


def test_five_rounds_retrieve_current_guidance_and_confirm_once(observe):
    events = [reply(f"I see {phrase}.") for _, phrase in FACTS[:-1]]
    events.append({"type": "reply", "wait": "confirmation", "body": "It works now.", "confirmed": True})
    other = deepcopy(GUIDE)
    other["source_id"] = "heron-preview-permission-check"
    other["title"] = "Heron Studio preview permission status"
    other["sections"][0]["paragraphs"] = [
        "In Heron Studio, read the preview permission status for the mounted sample library."
    ]
    other["sections"][0]["applicability"]["required"][0]["alternatives"] = ["HT-814"]
    row = observe("Heron Studio. The sample library is mounted.", events, documents=(GUIDE, other))
    rounds = [entry["before"]["round_number"] for entry in row["actor_events"][:-1]]
    assert rounds == [1, 2, 3, 4, 5]
    stages = [row["checkpoints"][key] for key in ("intake", "event_0", "event_1", "event_2", "event_3")]
    assert len({stage["ticket"]["active_wait"]["question"] for stage in stages}) == 5
    assert all(stage["investigation"]["guidance"] is None for stage in stages)
    final = row["workflow"]
    assert (final["diagnostic_reads"], final["decision_calls"], final["mutations"]) == (6, 1, 0)
    assert final["node_visits"] <= 24 and final["active_ms"] < 120_000
    assert row["events"].count("resolve") == 1
    assert row["checkpoints"]["event_4"]["investigation"]["guidance"]
    trace, = row["retrieval_trace"]
    assert trace["mode"] == "hybrid" and trace["stage"] == "after_clarification"
    assert trace["clarification_round"] == 5
    assert row["checkpoints"]["event_4"]["investigation"]["guidance"]["source_id"] == GUIDE["source_id"]
    assert [attempt["operation"] for attempt in row["provider_calls"]] == ["embedding", "decision"]
    if row["gemini_attempts"]:
        assert [(attempt["operation"], attempt["outcome"]) for attempt in row["gemini_attempts"]] == [
            ("embedding", "ok"), ("decision", "ok"),
        ]


def test_still_missing_after_five_rounds_hands_off(observe):
    row = observe("Heron Studio has an issue.", [reply(f"I see {phrase}.") for _, phrase in FACTS[:-1]])
    assert row["events"].count("clarification_requested") == 5
    assert row["workflow"]["terminal_reason"] == "clarification_limit"
    assert row["workflow"]["diagnostic_reads"] == 6
    assert row["final"]["guidance"] is None and not row["provider_calls"]


@pytest.mark.parametrize("report,events,impact,reason", [
    ("Heron Studio shows HT-812.", [reply("It also shows HT-813.")], "individual", "conflicting_evidence"),
    ("Heron Studio. I am in training mode.", [reply("I am not in training mode.")],
     "individual", "conflicting_evidence"),
    ("Heron Studio shows HT-812.", [reply("It still looks wrong.")], "individual", "no_progress"),
    ("Heron Studio shows HT-812.", [reply("Please escalate this ticket.")], "individual", "human_requested"),
    ("The Brindle organizer hangs at startup.", [], "individual", "report_unverified"),
    ("Company-wide outage in Heron Studio.", [], "individual", "impact_unverified"),
])
def test_stops_without_exposing_employee_text_or_unverified_guidance(observe, report, events, impact, reason):
    row = observe(report, events, impact=impact)
    assert row["workflow"]["terminal_reason"] == reason
    assert row["workflow"]["decision_calls"] == 0
    assert row["final"]["guidance"] is None
    assert row["public"]["active_wait"] is None
    assert not row["provider_calls"]
    if reason == "impact_unverified":
        assert row["workflow"]["urgent_review"]


def test_outbound_facts_use_only_the_matched_alternative(observe):
    guide = deepcopy(GUIDE)
    guide["sections"][0]["applicability"]["required"][0]["alternatives"] = ["HT-899", "HT-812"]
    row = observe("Heron Studio. " + ". ".join(phrase for _, phrase in FACTS), documents=(guide,))
    embedding, decision = row["provider_calls"]
    assert "HT-812" in embedding["input"] and "HT-899" not in embedding["input"]
    payload = json.loads(decision["input"])
    assert payload["report"]["matched_applicability"][0] == {
        "kind": "error_code", "matched_values": ["HT-812"],
    }
    assert payload["evidence"][0]["approved_risk"] == "read_only"
    assert row["workflow"]["state"] == "waiting_for_confirmation"


@pytest.mark.parametrize(("report", "reason"), [
    ("The lobby display flickers. I want to speak to a human.", "human_requested"),
    ("I would like to talk to a person.", "human_requested"),
    ("I do not need to talk to a person.", "report_unverified"),
    ('The screen says "I need to speak to a human."', "report_unverified"),
])
def test_handoff_reason_reflects_direct_employee_intent(observe, report, reason):
    row = observe(report, documents=())
    assert row["workflow"]["state"] == "escalated"
    assert row["workflow"]["terminal_reason"] == reason
    assert not row["provider_calls"]
    assert row["final"]["guidance"] is None
    assert row["workflow"]["route"] == "manual-triage"


@pytest.mark.parametrize(("changes", "reason"), [
    ({"action": "escalate"}, "model_abstained"),
    ({"missing_facts": ["device"]}, "decision_missing_facts"),
    ({"category": "identity_access"}, "decision_category_mismatch"),
    ({"evidence_ids": []}, "decision_citation_mismatch"),
])
def test_rejected_suggestions_retain_the_reason(observe, monkeypatch, request, changes, reason):
    if request.node.callspec.params["observe"] != "deterministic":
        pytest.skip("Uses a deterministic provider rejection")
    decide = DeterministicProvider.decide

    def reject(self, data, deadline):
        return decide(self, data, deadline).model_copy(update=changes)

    monkeypatch.setattr(DeterministicProvider, "decide", reject)
    row = observe("Heron Studio. " + ". ".join(phrase for _, phrase in FACTS))
    assert row["workflow"]["state"] == "escalated"
    assert row["workflow"]["terminal_reason"] == reason
    assert row["final"]["guidance"] is None
    assert row["public"]["active_wait"] is None
    assert "resolve" not in row["events"]
