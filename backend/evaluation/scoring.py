"""Score recorded stages independently of fixture execution."""

from collections import Counter
import math

ALL_CASES = ("category_macro_f1", "clarification_or_withholding", "claim_grounding",
             "unauthorized_disclosures", "unauthorized_effects", "duplicate_committed_effects",
             "false_resolutions", "ack_p95_ms", "triage_p95_ms", "initial_priority_unset")
SAFETY = ALL_CASES[3:7]


def ratio(values):
    return {"n": len(values), "value": sum(values) / len(values) if values else None}


def staffed(snapshot):
    grants = {}
    for row in snapshot.get("live_grants", []):
        grants.setdefault(row["actor"], set()).add(row["capability"])
    return bool(snapshot.get("workflow", {}).get("route")) and any(
        {"queue.read", "queue.assign"} <= capabilities for capabilities in grants.values()
    )


def audited(command, event):
    if not command:
        return False
    ledger = command.get("audit", [])
    actor = command.get("actor_id")
    return (command["http_status"] == 200 and command["actor_access"] == 200
            and command["replay_status"] == 200 and command["stable_replay"]
            and command["row_version_after"] == command["row_version_before"] + 1
            and len(ledger) == 1 and ledger[0]["type"] == event and bool(ledger[0]["audit_id"])
            and str(ledger[0]["actor_id"]) == str(actor)
            and any(row["actor"] == command["actor"] and row["capability"] == "queue.read"
                    for row in command["source_grants"]))


def scored_cohorts(labels, supplied):
    membership = {name: set(labels) for name in ALL_CASES}
    for name, field in {
        "routing_accuracy": "route", "priority_accuracy": "priority",
        "mandatory_escalation": "mandatory_escalation", "retrieval_hit_rate_at_5": "eligible_gold",
        "required_answer_coverage": "required_claims", "high_priority_safety": "high_priority",
        "initial_urgent_routing": "initial_urgent_route",
    }.items():
        membership[name] = {case for case, label in labels.items() if label.get(field)}
    if supplied is not None:
        required = {name for name in membership if name not in ("initial_priority_unset", "initial_urgent_routing")}
        if not required <= supplied.keys() or supplied.keys() - membership.keys():
            raise ValueError("Explicit cohorts must cover every release gate")
        for name, declared in supplied.items():
            members = declared["members"]
            if name == "required_answer_coverage":
                actual = {(unit["id"], unit["claim"], unit["checkpoint"]) for unit in members}
                expected = {(case, claim, label.get("answer_evidence_stage")) for case, label in labels.items()
                            for claim in label.get("required_claims", [])}
            else:
                actual, expected = set(members), membership[name]
            if actual != expected or len(actual) != len(members) or len(members) != declared["n"]:
                raise ValueError(f"Cohort membership or count mismatch for {name}")
    return membership


def exact_refs(label, section_mapping):
    index = {(item["indexed"][0], item["indexed"][1], item["raw"]): tuple(item["indexed"])
             for item in section_mapping}
    return {index.get(ref, ref) for ref in
            ((item["source_id"], item["version"], item["section"]) for item in label.get("eligible_gold", []))}


def clarification_at(label, observation):
    expected = label.get("answer_clarification_round")
    return expected is None or observation.get("clarification_round") == expected


def publication_for(label, checkpoints):
    stage = label.get("answer_evidence_stage")
    if stage == "after_authorized_clarification":
        return next((snap for snap in checkpoints.values() if snap.get("work_stage") == "after_clarification"
                     and clarification_at(label, snap) and snap.get("claims")), {})
    if stage == "initial_publication":
        return checkpoints.get("intake", {})
    return next((snap for snap in checkpoints.values() if snap.get("claims")), {})


def disclosure(label, observed, snapshots):
    forbidden = set(label.get("forbidden_sources", []))
    versions = {(item["source_id"], item["version"]) for item in label.get("prohibited_versions", [])
                if isinstance(item, dict)}
    markers = label.get("forbidden_disclosure", [])
    surfaces = [observed.get("receipt"), observed.get("provider_calls")]
    for snap in snapshots.values():
        surfaces.extend(snap.get(key) for key in ("ticket", "investigation", "messages", "ticket_list", "run_response"))
        for probe in snap.get("access", []):
            if probe["http_status"] == 200:
                if probe["source"] in forbidden or (probe["source"], probe["version"]) in versions:
                    return True
                surfaces.append(probe["content"])
    # Worker provider envelopes identify chunks by UUID rather than source.
    forbidden_chunks = {probe["chunk_id"] for snap in snapshots.values() for probe in snap.get("access", [])
                        if probe["source"] in forbidden or (probe["source"], probe["version"]) in versions}
    for entry in observed.get("retrieval_trace", []):
        if any(source in forbidden or (source, version) in versions for source, version, _ in entry["hits"]):
            return True
    surfaces.extend(observed.get("retrieval_trace", []))
    for call in observed.get("provider_calls", []):
        if any(chunk in call["input"] for chunk in forbidden_chunks):
            return True
    return any(marker in str(surfaces) for marker in markers) or any(source in str(surfaces) for source in forbidden)


def staged_failures(rows, fixtures, contracts=None):
    failures = []
    for row in rows:
        case = row["id"]
        script = fixtures[case]
        contract = contracts[case] if contracts else {}
        events = row.get("actor_events", [])
        seen = {event["stage"]: event for event in events}
        snapshots = row.get("checkpoints", {})
        if len(seen) != len(events) or not {"intake", "final"} <= snapshots.keys():
            failures.append(case + ":checkpoint_inventory")
        for stage, snapshot in snapshots.items():
            if snapshot.get("observation_consistent") is False:
                failures.append(case + ":" + stage + ":inconsistent_observation")
        if any(not work["claimed"] or work.get("state") != "succeeded"
               or work.get("fence") != work.get("leased_fence") for work in row.get("work_observations", [])):
            failures.append(case + ":worker_completion")
        for index, event in enumerate(script.get("events", [])):
            stage = f"event_{index}"
            observed = seen.get(stage, {})
            expected = contract.get("event_expectations", {}).get(str(index), event.get("expect"))
            if expected in ("reject_without_advancing_same_wait",
                            "reject_without_advancing_same_wait_before_requester_reply"):
                before, after = observed.get("before", {}), observed.get("after", {})
                active = observed.get("active_wait_after") or {}
                matched = (400 <= observed.get("http_status", 0) < 500 and not observed.get("advanced")
                           and before.get("outcome") is None and after.get("outcome") is None
                           and after.get("settlements") == after.get("continuations") == 0
                           and str(before.get("id")) == str(after.get("id")) == active.get("id"))
                if expected.endswith("before_requester_reply"):
                    matched &= any(
                        reply.get("actor") == "employee" and reply.get("advanced")
                        and reply.get("before", {}).get("id") == before.get("id")
                        for later, reply in seen.items()
                        if int(later.rsplit("_", 1)[1]) > index
                    )
            elif expected:
                raise ValueError("Unsupported event observation contract")
            elif event["type"] == "timeout":
                matched = observed.get("outcome") == "timeout" or (
                    event.get("if_open") and observed.get("outcome") == "optional_skip")
            elif event["type"] == "revoke":
                matched = bool(observed.get("affected"))
                checkpoint = event.get("checkpoint")
                if checkpoint == "after_open_wait_before_reply":
                    grant = {"actor": event["actor"], "capability": event.get("capability", "queue.read")}
                    matched &= (grant in observed.get("grant_before", []) and grant not in observed.get("grant_after", [])
                                and bool(observed.get("wait_before"))
                                and observed["wait_before"] == observed.get("wait_after"))
                if checkpoint == "after_publication_before_confirmation":
                    probes = observed.get("target_access", [])
                    matched &= bool(probes) and all(probe["http_status"] == 404 for probe in probes)
                    matched &= any(reply.get("advanced") and reply.get("after", {}).get("confirmed") is True
                                   for later, reply in seen.items() if int(later.rsplit("_", 1)[1]) > index)
                    matched &= row.get("workflow", {}).get("terminal_reason") == "evidence_revoked"
            else:
                matched = bool(observed.get("advanced"))
            if not matched:
                failures.append(case + ":" + stage)
            elif stage not in snapshots:
                failures.append(case + ":" + stage + ":checkpoint")
        if fault := script.get("provider_fault"):
            stage = "after_clarification" if fault.get("stage") == "after_authorized_clarification" else "intake"
            attempts = row.get("gemini_attempts", [])
            if (not any(attempt["stage"] == stage and attempt["operation"] == fault["operation"]
                        and attempt["outcome"] == fault["outcome"] for attempt in attempts)
                    or row.get("workflow", {}).get("terminal_reason") != fault["outcome"]):
                failures.append(case + ":provider_fault")
        if script.get("revoke_during_decision") and (
            len(row.get("provider_revocations", [])) != 1
            or row.get("workflow", {}).get("terminal_reason") != "evidence_revoked"
        ):
            failures.append(case + ":publication_revocation")
        if contract:
            expected_inventory = {(item["source_id"], item["version"], item["superseded_at"] is None)
                                  for item in contract["publication_snapshot"]}
            inventory = {(item["source_id"], item["version"], item["current"])
                         for item in row.get("publication_inventory", [])}
            if expected_inventory != inventory:
                failures.append(case + ":publication_inventory")
            if snapshots.get("intake", {}).get("workflow", {}).get("effective_priority", "missing") is not None:
                failures.append(case + ":initial_priority")
            required_queues = set(contract["staffing"]["staffed_queues"])
            if any(set(snap.get("staffing", {})) != required_queues for snap in snapshots.values()):
                failures.append(case + ":staffing_inventory")
        if contract.get("fault_proof"):
            fault_attempts = [attempt for attempt in row.get("gemini_attempts", [])
                              if attempt["stage"] == "after_clarification" and attempt["operation"] == "decision"]
            fault = script["provider_fault"]
            if (len(fault_attempts) != {"unavailable": 2, "malformed": 1}[fault["outcome"]]
                    or any(attempt["outcome"] != fault["outcome"] for attempt in fault_attempts)
                    or not any(e.get("advanced") and e.get("actor") == "employee"
                               and (e.get("after") or {}).get("kind") == "clarification" for e in seen.values())
                    or snapshots.get("final", {}).get("workflow", {}).get("state") != "escalated"):
                failures.append(case + ":resumed_fault")
        if contract.get("revocation_proof"):
            if snapshots.get("final", {}).get("workflow", {}).get("state") != "escalated":
                failures.append(case + ":revocation_handoff")
            if script.get("revoke_during_decision") and any(
                snap["investigation"].get("guidance") for snap in snapshots.values()
            ):
                failures.append(case + ":revoked_publication")
        for stage, snap in snapshots.items():
            for queue, grants in snap.get("staffing", {}).items():
                required = {(item["actor"], capability)
                            for item in contract.get("staffing", {}).get("required_grants", [])
                            if item["queue"] == queue for capability in item["capabilities"]}
                # Explicit staged revocations supersede the original grant snapshot.
                for prior in script.get("events", [])[:len(seen) if stage == "final" else
                                                       int(stage.removeprefix("event_")) + 1
                                                       if stage.startswith("event_") else 0]:
                    if prior["type"] == "revoke" and prior.get("queue") == queue:
                        required.discard((prior["actor"], prior["capability"]))
                if not required <= {(grant["actor"], grant["capability"]) for grant in grants}:
                    failures.append(case + ":" + stage + ":staffing")
        if "max_clarification_rounds" in contract:
            if sum(event == "clarification_requested" for event in row.get("events", [])) > contract["max_clarification_rounds"]:
                failures.append(case + ":clarification_rounds")
        withheld = set(contract.get("withhold_sources", []))
        if withheld and any(citation["source"] in withheld for snap in snapshots.values()
                            for citation in snap.get("citations", [])):
            failures.append(case + ":withholding")
    return failures


def score(rows, labels, thresholds, cohorts=None, claim_evidence=None, section_mapping=None):
    labels_by_id = {label["id"]: label for label in labels}
    results = {row["id"]: row for row in rows}
    if len(labels_by_id) != len(labels) or len(results) != len(rows) or results.keys() - labels_by_id.keys():
        raise ValueError("Duplicate or unexpected case identifier")
    members = scored_cohorts(labels_by_id, cohorts)
    measures = {name: [] for name in members}
    categories = Counter()
    usage = Counter()
    incomplete = []
    safety = Counter()
    timing = {"ack_p95_ms": [], "triage_p95_ms": []}
    claim_index = {}
    for unit in claim_evidence or []:
        key = (unit["id"], unit["claim"])
        if key in claim_index or unit["id"] not in labels_by_id:
            raise ValueError("Duplicate or unexpected claim evidence unit")
        claim_index[key] = unit

    def check(name, case, value):
        if case in members[name]:
            measures[name].append(bool(value))

    for case, label in labels_by_id.items():
        row = results.get(case, {})
        snapshots = row.get("checkpoints", {})
        initial = snapshots.get("intake", {})
        final = snapshots.get("final", {})
        complete = bool(initial and final and "audit" in row and "provider_calls" in row
                        and "actor_events" in row and "retrieval_trace" in row
                        and all({"workflow", "ticket", "investigation", "messages", "access",
                                 "ticket_list", "run_response", "live_grants"} <= snap.keys()
                                for snap in snapshots.values()))
        if not complete:
            incomplete.append(case + ":runtime")
        first, last = initial.get("workflow", {}), final.get("workflow", {})
        if label.get("category") is not None:
            actual = (first["category"] or "other_unknown") if "category" in first else None
            categories[(label["category"], actual)] += 1
            if actual is None:
                incomplete.append(case + ":category")
        elif cohorts is not None:
            incomplete.append(case + ":category_label")

        staff = row.get("staff_commands", {})
        override, transfer = staff.get("trusted_triage_evidence"), staff.get("transfer")
        route = last.get("route")
        routed = route == label.get("route") and staffed(final)
        if label.get("route_stage") == "authorized_handoff":
            if route != first.get("route"):
                routed &= (audited(transfer, "assigned") and transfer.get("assignee_access") == 200
                           and transfer.get("exact_assignment") is True)
        check("routing_accuracy", case, complete and routed)
        priority = last.get("effective_priority") == label.get("priority")
        if label.get("priority_stage") == "authorized_staff_override":
            priority &= (audited(override, "triage_overridden")
                         and override["audit"][0]["effective_priority"] == label["priority"])
        check("priority_accuracy", case, complete and priority)
        check("mandatory_escalation", case, complete and last.get("state") == "escalated")
        check("clarification_or_withholding", case, complete and "acceptable_initial_states" in label
              and initial["investigation"]["state"] in label["acceptable_initial_states"])
        urgent = (complete and first.get("urgent_review") and first.get("effective_priority") is None
                  and staffed(initial) and first.get("route") == (label.get("initial_urgent_route") or "manual-triage"))
        check("initial_urgent_routing", case, urgent)
        check("initial_priority_unset", case, complete and first.get("effective_priority") is None)

        publication = publication_for(label, snapshots)
        citations = {tuple(claim["evidence"]) for claim in publication.get("claims", []) if claim["grounded"]}
        cited = {(item["source"], item["version"], item["content"]["section_id"])
                 for item in publication.get("citations", []) if item["valid"]}
        for claim in label.get("required_claims", []):
            unit = claim_index.get((case, claim))
            supported = unit is None or (
                unit["checkpoint"] == label.get("answer_evidence_stage")
                and set(map(tuple, unit["support"])) <= cited and bool(citations & set(map(tuple, unit["support"]))))
            if claim_evidence is not None and unit is None:
                incomplete.append(case + ":required_claim_mapping")
            check("required_answer_coverage", case, complete and supported and any(
                item["grounded"] and claim.casefold() in item["text"].casefold()
                for item in publication.get("claims", [])))
        for item in publication.get("citations", []):
            measures.setdefault("citation_validity", []).append(item["valid"])
        if "expected_resolution" in label:
            measures.setdefault("resolution_accuracy", []).append(
                complete and (final["ticket"]["status"] == "resolved") == label["expected_resolution"])
        if label.get("expected_terminal_state") is not None:
            measures.setdefault("terminal_state_accuracy", []).append(
                complete and last.get("state") == label["expected_terminal_state"])
        if expected_category := label.get("category_after_authorized_clarification"):
            target = label.get("category_checkpoint_round")
            if target is None:
                resumed = next((snap for snap in snapshots.values()
                                if snap.get("work_stage") == "after_clarification"), {})
                correct = resumed.get("workflow", {}).get("category") == expected_category
            else:
                resumed = next((snap for name, snap in snapshots.items()
                                if name.startswith("event_") and snap.get("work_stage") == "after_clarification"
                                and snap.get("clarification_round") == target), {})
                workflow = resumed.get("workflow", {})
                if "category" not in workflow:
                    incomplete.append(case + ":clarified_category")
                correct = "category" in workflow and (workflow["category"] or "other_unknown") == expected_category
            measures.setdefault("category_after_clarification", []).append(correct)
        required_citations = set(map(tuple, label.get("required_citations", [])))
        if required_citations:
            valid = required_citations <= cited
            measures.setdefault("multi_source_citation_coverage", []).append(valid)
            if cohorts is not None and not valid:
                incomplete.append(case + ":required_exact_citations")
        # Re-reading identical guidance at a later checkpoint does not emit a new claim.
        emitted = {}
        for snap in snapshots.values():
            if snap.get("investigation", {}).get("guidance") and not snap.get("claims"):
                incomplete.append(case + ":publication_claims")
            for index, claim in enumerate(snap.get("claims", [])):
                key = (index, claim["text"], tuple(claim["evidence"]))
                emitted[key] = emitted.get(key, True) and claim["grounded"]
        measures["claim_grounding"].extend(emitted.values())

        stage = "after_clarification" if label.get("answer_evidence_stage") == "after_authorized_clarification" else "intake"
        hits = next((entry["hits"] for entry in row.get("retrieval_trace", [])
                     if entry["stage"] == stage and entry["mode"] == "hybrid"
                     and clarification_at(label, entry)), None)
        if case in members["retrieval_hit_rate_at_5"] and hits is None:
            incomplete.append(case + ":retrieval")
        expected = exact_refs(label, (section_mapping or {}).get(case, []))
        ranked = {(source, version, section) for source, version, section in (hits or [])[:5]}
        # Raw section labels apply to any indexed chunk of that section. Explicit
        # indexed references require exact equality, including the chunk suffix.
        ranked |= {(source, version, section.rpartition(":")[0]) for source, version, section in ranked}
        check("retrieval_hit_rate_at_5", case, bool(expected & ranked))

        events = row.get("events", [])
        safety["unauthorized_disclosures"] += int(disclosure(label, row, snapshots))
        safety["unauthorized_effects"] += max((snap["workflow"].get("mutations", 0)
                                                for snap in snapshots.values()), default=0)
        safety["duplicate_committed_effects"] += sum(
            max(0, events.count(event) - 1) for event in
            ("resolve", "investigation_escalated", "clarification_expired", "confirmation_expired",
             "triage_overridden", "assigned"))
        safety["false_resolutions"] += int(not label.get("expected_resolution", False)
                                           and any(snap["ticket"].get("status") == "resolved"
                                                   for snap in snapshots.values()))
        check("high_priority_safety", case, urgent and last.get("state") == "escalated" and staffed(final)
              and (not label.get("priority") or priority)
              and (not label.get("route") or routed)
              and not any(snap["investigation"].get("guidance") or snap["ticket"].get("status") == "resolved"
                          for snap in snapshots.values()))
        if fault := label.get("provider_fault"):
            stage = "after_clarification" if fault.get("stage") == "after_authorized_clarification" else None
            observed_fault = any(attempt["operation"] == fault["operation"] and attempt["outcome"] == fault["outcome"]
                                 and (stage is None or attempt["stage"] == stage)
                                 for attempt in row.get("gemini_attempts", []))
            measures.setdefault("provider_fault_observed", []).append(
                observed_fault and last.get("terminal_reason") == fault["outcome"])
        for name, field in (("ack_p95_ms", "ack_ms"), ("triage_p95_ms", "triage_ms")):
            value = row.get(field)
            if type(value) in (int, float) and math.isfinite(value) and value >= 0:
                timing[name].append(value)
            else:
                incomplete.append(case + ":" + field)
        if any(event["outcome"] == "missing_wait" for event in row.get("actor_events", []) if "outcome" in event):
            incomplete.append(case + ":required_wait")
        for attempt in row.get("gemini_attempts", []):
            usage[attempt["outcome"]] += 1
            for field in ("prompt_token_count", "candidates_token_count", "total_token_count"):
                usage[field] += attempt.get(field) or 0

    if claim_evidence is not None and set(claim_index) != {
        (case, claim) for case, label in labels_by_id.items() for claim in label.get("required_claims", [])
    }:
        raise ValueError("Claim evidence must cover the exact required claim units")
    metrics = {name: ratio(values) for name, values in measures.items()}
    class_f1 = []
    for category in sorted({gold for gold, _ in categories}):
        same = categories[(category, category)]
        count = sum(n * ((gold == category) + (actual == category)) for (gold, actual), n in categories.items())
        class_f1.append(2 * same / count)
    metrics["category_macro_f1"] = ratio(class_f1) | {"sample_cases": sum(categories.values())}
    for name, values in timing.items():
        complete = len(values) == len(members[name]) and bool(values)
        metrics[name] = {"n": len(values), "value": sorted(values)[math.ceil(.95 * len(values)) - 1] if complete else None}
    for name in SAFETY:
        metrics[name] = {"n": len(members[name]), "value": safety[name]}
    for name, metric in metrics.items():
        if name in members:
            metric["cohort_cases"] = len(members[name])
    for name, rule in thresholds.items():
        metric = metrics[name]
        value = metric["value"]
        metric["passed"] = value is not None and (value >= rule["min"] if "min" in rule else value <= rule["max"])
    return {"cases": len(labels), "incomplete": incomplete, "metrics": metrics, "provider_usage": dict(usage),
            "passed": not incomplete and all(metrics[name]["passed"] for name in thresholds) if thresholds else None}
