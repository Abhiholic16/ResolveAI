"""Run one explicitly permitted synthetic partition against isolated databases."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import logging
from pathlib import Path
import os
import secrets
from time import monotonic
from uuid import uuid4
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from pydantic import TypeAdapter
from sqlalchemy import text
from starlette.testclient import TestClient

from app.ai_provider import Decision, GeminiProvider, ProviderError, SyntheticText
from app.database import make_engine
from app.evidence import Citation, EvidenceScope, search
from app.evidence_ingest import EvidenceDocument, backfill, ingest
from app.human_waits import expire_due
from app.main import create_app
from app.seed_demo import SLUG, fixture_id, seed
from app.settings import Settings
from app.worker import process
from app.worker_store import WorkerStore
from evaluation.provider_faults import fault_adapter
from evaluation.scoring import score

ORIGIN = "http://127.0.0.1:8080"
TICKETS = "/api/v1/tickets"
MODES = ("lexical", "vector", "hybrid")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_bundle(path, allow_frozen):
    manifest = read(path / "manifest.json")
    if manifest["partition"] == "held-out":
        reviews = manifest.get("human_review_records", [])
        if (not allow_frozen or manifest["status"] != "frozen"
                or not manifest.get("owner_approval_record")
                or len({review["reviewer_id"] for review in reviews if review.get("record")}) < 2):
            raise ValueError("Held-out execution requires two independent review records and an owner-approved freeze")
        expected = {"cases.json", "fixtures.json", "answer-key.json", "thresholds.json"}
        if set(manifest["files_sha256"]) != expected:
            raise ValueError("Frozen manifest must cover all execution and scoring inputs")
    elif manifest["partition"] != "development" or manifest["status"] != "development":
        raise ValueError("Unsupported evaluation partition")
    for name, digest in manifest.get("files_sha256", {}).items():
        if Path(name).name != name or sha256((path / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Bundle integrity check failed")
    cases = read(path / "cases.json")
    fixtures = read(path / "fixtures.json")
    if len({case["id"] for case in cases}) != len(cases) or set(fixtures) != {case["id"] for case in cases}:
        raise ValueError("Each distinct case requires one fixture")
    if manifest["partition"] == "development" and "shared_documents" in manifest:
        source = Path(manifest["shared_documents"])
        documents = read(path / source)
        for fixture in fixtures.values():
            fixture.setdefault("documents", documents)
    return manifest, cases, fixtures


class DeterministicProvider:
    def embed(self, data, deadline, *, title=None):
        vector = [0.0] * 768
        for token in data.value.casefold().split():
            index = int.from_bytes(sha256(token.encode()).digest()[:2]) % len(vector)
            vector[index] += 1
        return vector

    def decide(self, data, deadline):
        evidence = json.loads(data.value)["evidence"]
        return Decision(action="suggest", category=evidence[0]["category"], evidence_ids=[row["id"] for row in evidence],
                        rationale="The supplied procedure applies.",
                        missing_facts=[])


class FaultProvider:
    def __init__(self, provider, fault, calls, hook, fault_transport):
        self.provider = provider
        self.fault = fault
        self.calls = calls
        self.hook = hook
        self.fault_transport = fault_transport

    def embed(self, data, deadline, *, title=None):
        self.calls.append("embedding")
        if self.fault and self.fault["operation"] == "embedding":
            if self.fault_transport:
                return self.fault_transport.embed(data, deadline, title=title)
            raise ProviderError(self.fault["outcome"])
        return self.provider.embed(data, deadline, title=title)

    def decide(self, data, deadline):
        self.calls.append("decision")
        if self.fault and self.fault["operation"] == "decision":
            if self.fault_transport:
                return self.fault_transport.decide(data, deadline)
            raise ProviderError(self.fault["outcome"])
        decision = self.provider.decide(data, deadline)
        self.hook()
        return decision


class AttemptLog(logging.Handler):
    def __init__(self):
        super().__init__()
        self.attempts = []

    def emit(self, record):
        if record.msg == "gemini_attempt %s":
            self.attempts.append(json.loads(record.args[0]))


@contextmanager
def database(settings):
    # Apply schema only after creating a new database. Drop only that generated database.
    admin = make_engine(settings).execution_options(isolation_level="AUTOCOMMIT")
    name = "resolveai_eval_" + uuid4().hex
    password = secrets.token_urlsafe(24)
    try:
        with admin.connect() as db:
            db.execute(text(f"CREATE DATABASE {name}"))
        with patch.dict(os.environ, {
            "POSTGRES_DB": name, "AUTH_ORIGIN": ORIGIN, "AUTH_LOCAL_HTTP": "true",
            "AUTH_ORGANIZATION": SLUG, "DEMO_SEED_PASSWORD": password,
            "PHASE3_INVESTIGATION_ENABLED": "true",
        }):
            command.upgrade(Config("alembic.ini"), "head")
            seed()
            yield Settings(), password
    finally:
        with admin.connect() as db:
            db.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def login(client, actor, password):
    response = client.post("/api/v1/session", headers={"Origin": ORIGIN, "X-CSRF-Token": "login"},
                           json={"login": actor, "password": password})
    response.raise_for_status()
    return {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


def post(client, path, auth, payload):
    return client.post(path, headers=auth | {"Idempotency-Key": uuid4().hex}, json=payload)


def revoke(engine, change):
    with engine.begin() as db:
        if "source_id" in change:
            db.execute(text("""UPDATE evidence_documents SET revoked_at=clock_timestamp()
                WHERE organization_id=:org AND source_id=:source_id AND version=:version"""),
                       change | {"org": fixture_id(SLUG)})
        else:
            db.execute(text("""UPDATE grants g SET revoked_at=clock_timestamp()
                FROM queues q WHERE q.id=g.queue_id AND g.user_id=:actor AND g.organization_id=:org
                   AND q.slug=:queue AND g.capability='queue.read'"""),
                       change | {"org": fixture_id(SLUG), "actor": fixture_id(change["actor"])})


def run_case(settings, case, fixture, mode):
    documents = TypeAdapter(list[EvidenceDocument]).validate_python(fixture["documents"])
    with database(settings) as (isolated, password):
        with TestClient(create_app(isolated), base_url=ORIGIN) as employee:
            engine = employee.app.state.engine
            with engine.begin() as db:
                ingest(db, SLUG, documents)
                for grant in fixture.get("queue_grants", []):
                    for capability in ("queue.read", "queue.assign"):
                        db.execute(text("""INSERT INTO grants (organization_id, user_id, queue_id, capability)
                            SELECT organization_id, :actor, id, :capability FROM queues
                            WHERE slug=:queue AND organization_id=:org ON CONFLICT DO NOTHING"""),
                            grant | {"actor": fixture_id(grant["actor"]),
                                     "org": fixture_id(SLUG), "capability": capability})
            provider = GeminiProvider(isolated) if mode == "live" else DeterministicProvider()
            log = AttemptLog()
            logger = logging.getLogger("app.ai_provider")
            level = logger.level
            logger.setLevel(logging.INFO)
            logger.addHandler(log)
            try:
                backfill(engine, SLUG, provider, isolated.gemini_embedding_model, 500)
                log.attempts.clear()
                fault = fixture.get("provider_fault") if mode == "live" else None
                with fault_adapter(isolated, fault) as transport:
                    return exercise(employee, password, engine, provider, log, case, fixture, isolated, transport)
            finally:
                logger.removeHandler(log)
                logger.setLevel(level)
                if mode == "live":
                    provider.close()


def exercise(employee, password, engine, provider, log, case, fixture, settings, fault_transport):
    auth = login(employee, "employee", password)
    start = monotonic()
    receipt = post(employee, TICKETS, auth, {
        "summary": "Synthetic evaluation " + case["id"], "description": case["report"],
        "reported_impact": case["reported_impact"],
    })
    receipt.raise_for_status()
    ack_ms = (monotonic() - start) * 1000
    ticket_id = receipt.json()["id"]
    path = TICKETS + "/" + ticket_id
    worker = WorkerStore(engine)
    calls = []
    revocation = fixture.get("revoke_during_decision")
    wrapped = FaultProvider(provider, fixture.get("provider_fault"), calls,
                            lambda: revoke(engine, revocation) if revocation else None, fault_transport)

    def work():
        lease = worker.claim("isolated-evaluation")
        if lease:
            process(worker, lease, wrapped, settings.gemini_embedding_model)

    work()
    initial_response = employee.get(path + "/investigation").json()
    published = initial_response.get("guidance")
    claim_observations = []
    citation_checks = []
    published_citations = []
    if published:
        citation_url = f"{path}/evidence/{published['source_id']}/{published['version']}/{published['chunk_id']}"
        citation = employee.get(citation_url)
        valid = citation.status_code == 200 and all(
            citation.json()[key] == published[key] for key in ("source_id", "version", "body")
        ) and citation.json()["id"] == published["chunk_id"]
        citation_checks.append(valid)
        if valid:
            item = citation.json()
            published_citations.append([item["source_id"], item["version"], item["section_id"]])
        for source in published.get("supporting_citations", []):
            url = f"{path}/evidence/{source['source_id']}/{source['version']}/{source['chunk_id']}"
            supporting = employee.get(url)
            verified = supporting.is_success and all(
                supporting.json()[key] == source[key] for key in ("source_id", "version")
            ) and supporting.json()["id"] == source["chunk_id"]
            citation_checks.append(verified)
            if verified:
                item = supporting.json()
                published_citations.append([item["source_id"], item["version"], item["section_id"]])
        # Employee guidance is extractive. Count nonempty paragraphs as units.
        claim_observations = [valid for paragraph in published["body"].split("\n\n") if paragraph.strip()]
    first_observable = employee.get(path).json()
    triage_ms = (monotonic() - start) * 1000
    statuses = []
    for event in fixture.get("events", []):
        if event["type"] == "revoke":
            revoke(engine, event)
            continue
        wait = employee.get(path).json()["active_wait"]
        if not wait or wait["kind"] != event["wait"]:
            if not event.get("if_open"):
                statuses.append({"event": event["type"], "outcome": "missing_wait"})
            continue
        if event["type"] == "timeout":
            with engine.begin() as db:
                db.execute(text("UPDATE human_waits SET deadline=clock_timestamp() - interval '1 second' WHERE id=:id"),
                           {"id": wait["id"]})
            expire_due(engine)
            statuses.append({"event": "timeout", "outcome": "clock_advanced"})
        else:
            actor = event.get("actor", "employee")
            with TestClient(employee.app, base_url=ORIGIN) as client:
                actor_auth = login(client, actor, password)
                payload = {"wait_id": wait["id"], "body": event["body"],
                           "audience": "public" if actor == "employee" else "internal"}
                if "confirmed" in event:
                    payload["confirmed"] = event["confirmed"]
                response = post(client, path + "/messages", actor_auth, payload)
                statuses.append({"event": event["type"], "http_status": response.status_code,
                                 "advanced": response.is_success and response.json()["advanced_wait"]})
        if event.get("revoke_before_resume"):
            revoke(engine, event["revoke_before_resume"])
        work()

    trusted = fixture.get("trusted_triage_evidence")
    trusted_triage = None
    if trusted:
        with TestClient(employee.app, base_url=ORIGIN) as engineer:
            engineer_auth = login(engineer, trusted["verified_by"], password)
            ticket = engineer.get(path)
            if ticket.is_success:
                before = ticket.json()
                triage = post(engineer, path + "/triage-override", engineer_auth, {
                    "expected_version": before["row_version"], "reason": trusted["observation"],
                    "category": trusted["category"], "verified_impact": trusted["verified_impact"],
                    "verified_urgency": trusted["verified_urgency"],
                    "effective_priority": trusted["effective_priority"],
                })
                trusted_triage = {"http_status": triage.status_code, "before": before,
                                  "after": triage.json() if triage.is_success else None}
            else:
                trusted_triage = {"http_status": ticket.status_code}
    attempts = list(log.attempts)
    public = employee.get(path).json()
    final = employee.get(path + "/investigation").json()
    messages = employee.get(path + "/messages").json()
    scope = EvidenceScope(fixture_id(SLUG), fixture_id("employee"), "employee")
    vector = provider.embed(SyntheticText(case["report"]), monotonic() + 21)
    with engine.connect() as db:
        rankings = {}
        for retrieval in MODES:
            before = monotonic()
            rows = search(db, scope, case["report"], mode=retrieval, embedding=vector)
            rankings[retrieval] = {"latency_ms": (monotonic() - before) * 1000, "hits": [
                [row.source_id, row.version, row.section_id] for row in rows]}
        run = db.execute(text("""SELECT r.state, r.terminal_reason, r.mutations, r.decision_calls,
             t.category, t.effective_priority, q.slug AS route, t.urgent_review
             FROM workflow_runs r JOIN tickets t ON t.id=r.ticket_id LEFT JOIN queues q ON q.id=t.queue_id
             WHERE r.ticket_id=:ticket"""), {"ticket": ticket_id}).mappings().one()
        events = db.execute(text("SELECT type FROM domain_events WHERE ticket_id=:ticket ORDER BY row_version"),
                            {"ticket": ticket_id}).scalars().all()
        citations = db.execute(text("""SELECT source_id, version, id FROM evidence_chunks
            WHERE organization_id=:org ORDER BY source_id, version, section_id"""),
            {"org": fixture_id(SLUG)}).fetchall()
    access = [{"source": source, "version": version, "http_status":
               employee.get(f"{path}/evidence/{source}/{version}/{chunk}").status_code}
              for source, version, chunk in citations]
    return {"id": case["id"], "ack_ms": ack_ms, "triage_ms": triage_ms, "initial": initial_response,
            "first_wait": first_observable["active_wait"], "final": final, "public": public,
            "messages": messages, "workflow": dict(run), "events": events, "actor_events": statuses,
            "provider_calls": calls, "gemini_attempts": attempts, "retrieval": rankings, "access": access,
            "claim_observations": claim_observations, "citation_checks": citation_checks,
            "published_citations": published_citations,
            "trusted_triage": trusted_triage, "provider_fault_method": ("sdk_local_http" if fault_transport
                  else "adapter_mock" if fixture.get("provider_fault") else None)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--mode", choices=["deterministic", "mocked", "live"], default="deterministic")
    parser.add_argument("--allow-frozen", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest, cases, fixtures = load_bundle(args.bundle, args.allow_frozen)
    labels = thresholds = None
    if (args.bundle / "answer-key.json").exists():
        labels = read(args.bundle / "answer-key.json")
        if {label["id"] for label in labels} != {case["id"] for case in cases} or len(labels) != len(cases):
            raise ValueError("Exactly one scoring label is required per case")
        thresholds = read(args.bundle / "thresholds.json")
        if manifest["partition"] == "held-out":
            proposed = read(Path(__file__).with_name("thresholds.json"))
            for name, rule in proposed.items():
                direction, minimum = next(iter(rule.items()))
                candidate = thresholds.get(name, {}).get(direction)
                if candidate is None or (candidate < minimum if direction == "min" else candidate > minimum):
                    raise ValueError(f"The frozen scoring configuration weakens {name}")
    settings = Settings()
    results = []
    for case in cases:
        try:
            results.append(run_case(settings, case, fixtures[case["id"]], args.mode))
        except Exception as error:
            results.append({"id": case["id"], "failed_request": type(error).__name__})
    result = {"partition": manifest["partition"], "mode": args.mode, "results": results}
    if labels is not None:
        result["score"] = score(results, labels, thresholds)
        report = ["# ResolveAI evaluation report", "", f"Partition: {manifest['partition']}. Mode: {args.mode}.",
                  "", "| Metric | Sample size | Observed | Gate |", "| --- | ---: | ---: | --- |"]
        for name, metric in result["score"]["metrics"].items():
            report.append(f"| {name} | {metric['n']} | {metric['value']} | {metric.get('passed', 'report only')} |")
        report.extend(["", f"Overall gate passed: {result['score']['passed']}.",
                       f"Incomplete evidence: {len(result['score']['incomplete'])}."])
        args.output.with_suffix(".md").write_text("\n".join(report) + "\n", encoding="utf-8")
    args.output.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    if any("failed_request" in row for row in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
