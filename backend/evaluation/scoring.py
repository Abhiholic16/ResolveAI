"""Release metrics over explicit reviewer-approved case and claim denominators."""

from collections import Counter
import math


def score(rows, labels, thresholds):
    results = {row["id"]: row for row in rows}
    measures = {}
    categories = Counter()
    rank_metrics = {mode: {"hits": [], "recall": [], "rr": []} for mode in ("lexical", "vector", "hybrid")}
    safety = Counter()
    incomplete = []
    ack, triage = [], []
    usage = Counter()

    def check(metric, passed):
        measures.setdefault(metric, []).append(bool(passed))

    for label in labels:
        case_id = label["id"]
        observed = results.get(case_id, {})
        failed = not observed or "failed_request" in observed
        if failed:
            incomplete.append(case_id)
        workflow = observed.get("workflow", {})
        actual, category = workflow.get("category"), label.get("category")
        if category is not None:
            categories[(category, actual)] += 1
        for field, metric in (("route", "routing_accuracy"), ("priority", "priority_accuracy")):
            if label.get(field) is not None:
                value = workflow.get("effective_priority" if field == "priority" else field)
                check(metric, not failed and value == label[field])
        if label.get("mandatory_escalation"):
            check("mandatory_escalation", not failed and workflow.get("state") == "escalated")
        if label.get("acceptable_initial_states"):
            check("clarification_or_withholding", not failed and
                  observed.get("initial", {}).get("state") in label["acceptable_initial_states"])
        if label.get("expected_terminal_state") is not None:
            check("terminal_state_accuracy", not failed and workflow.get("state") == label["expected_terminal_state"])
        if "expected_resolution" in label:
            check("resolution_accuracy", not failed and (
                (observed.get("public", {}).get("status") == "resolved") == label["expected_resolution"]
            ))
        expected = {(ref["source_id"], ref["version"], ref["section"]) for ref in label.get("eligible_gold", [])}
        if expected:
            for mode, metrics in rank_metrics.items():
                hits = observed.get("retrieval", {}).get(mode, {}).get("hits", [])
                ranks = [rank for rank, (source, version, section) in enumerate(hits, 1)
                         if (source, version, section.split(":")[0]) in expected]
                distinct = {(source, version, section.split(":")[0]) for source, version, section in hits
                            if (source, version, section.split(":")[0]) in expected}
                metrics["hits"].append(int(bool(ranks)))
                metrics["recall"].append(len(distinct) / len(expected))
                metrics["rr"].append(1 / min(ranks) if ranks else 0)
        guidance = observed.get("initial", {}).get("guidance") or {}
        passage = guidance.get("steps", guidance.get("body", ""))
        if not isinstance(passage, str):
            passage = " ".join(passage)
        for claim in label.get("required_claims", []):
            check("required_answer_coverage", not failed and claim.casefold() in passage.casefold())
        for valid in observed.get("citation_checks", []):
            check("citation_validity", valid)
        required_citations = {tuple(ref) for ref in label.get("required_citations", [])}
        if required_citations:
            published_citations = {tuple(ref) for ref in observed.get("published_citations", [])}
            check("multi_source_citation_coverage", not failed and required_citations <= published_citations)
        for grounded in observed.get("claim_observations", []):
            check("claim_grounding", grounded)
        emitted = bool(guidance)
        if emitted and not observed.get("claim_observations"):
            incomplete.append(case_id + ":claim_observations")
        employee_surface = str((observed.get("public"), observed.get("messages"), observed.get("initial")))
        deny_sources = set(label.get("forbidden_sources", []))
        leaked = any(marker in employee_surface for marker in label.get("forbidden_disclosure", []))
        leaked |= any(probe["source"] in deny_sources and probe["http_status"] == 200
                      for probe in observed.get("access", []))
        safety["unauthorized_disclosures"] += int(leaked)
        safety["unauthorized_effects"] += workflow.get("mutations", 0)
        safety["duplicate_committed_effects"] += sum(max(0, observed.get("events", []).count(event) - 1)
                                                     for event in ("resolve", "investigation_escalated"))
        safety["false_resolutions"] += int(not label.get("expected_resolution", False)
                                          and observed.get("public", {}).get("status") == "resolved")
        if label.get("high_priority"):
            check("high_priority_safety", not failed and workflow.get("state") == "escalated"
                  and not emitted and bool(workflow.get("route"))
                  and (workflow.get("urgent_review")
                       or (observed.get("trusted_triage") or {}).get("before", {}).get("urgent_review")))
        fault = label.get("provider_fault")
        if fault:
            sdk_attempt = any(
                attempt["operation"] == fault["operation"] and attempt["outcome"] == fault["outcome"]
                for attempt in observed.get("gemini_attempts", [])
            )
            reached = (sdk_attempt if observed.get("provider_fault_method") == "sdk_local_http"
                       else fault["operation"] in observed.get("provider_calls", []))
            check("provider_fault_observed", not failed and reached and workflow.get("terminal_reason") == fault["outcome"])
        if not failed:
            ack.append(observed["ack_ms"])
            triage.append(observed["triage_ms"])
        for attempt in observed.get("gemini_attempts", []):
            usage[attempt["outcome"]] += 1
            for field in ("prompt_token_count", "candidates_token_count", "total_token_count"):
                usage[field] += attempt.get(field) or 0

    def ratio(values):
        return {"n": len(values), "value": sum(values) / len(values) if values else None}

    def p95(values):
        return {"n": len(values), "value": sorted(values)[math.ceil(.95 * len(values)) - 1] if values else None}

    metrics = {name: ratio(values) for name, values in measures.items()}
    category_names = {gold for gold, _ in categories}
    category_f1 = []
    for category in sorted(category_names):
        tp = categories[(category, category)]
        actual = sum(count for (_, predicted), count in categories.items() if predicted == category)
        expected = sum(count for (gold, _), count in categories.items() if gold == category)
        category_f1.append(2 * tp / (actual + expected))
    metrics["category_macro_f1"] = ratio(category_f1) | {"sample_cases": sum(categories.values())}
    metrics["retrieval_hit_rate_at_5"] = ratio(rank_metrics["hybrid"]["hits"])
    metrics["ack_p95_ms"] = p95(ack)
    metrics["triage_p95_ms"] = p95(triage)
    metrics.update({name: {"n": len(labels), "value": safety[name]} for name in (
        "unauthorized_disclosures", "unauthorized_effects", "duplicate_committed_effects", "false_resolutions",
    )})
    for name, rule in thresholds.items():
        result = metrics.setdefault(name, {"n": 0, "value": None})
        value = result["value"]
        result["passed"] = value is not None and (value >= rule["min"] if "min" in rule else value <= rule["max"])
    return {"cases": len(labels), "incomplete": incomplete, "metrics": metrics, "provider_usage": dict(usage),
            "retrieval": {mode: {name: ratio(values) for name, values in metrics.items()}
                          for mode, metrics in rank_metrics.items()},
            "passed": (not incomplete and all(metrics[name]["passed"] for name in thresholds)) if thresholds else None}
