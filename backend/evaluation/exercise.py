"""Inputs and observations for the isolated case driver."""

from contextlib import ExitStack
import json
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text
from starlette.testclient import TestClient

from app import worker_investigation
from app.seed_demo import SLUG, fixture_id
from app.worker import process
from app.worker_store import WorkerStore
from evaluation.stages import audit, checkpoint, expire_wait, live_grants, require, ticket_reads, wait_state

ORIGIN = "http://127.0.0.1:8080"
TICKETS = "/api/v1/tickets"
MODES = ("lexical", "vector", "hybrid")


def login(client, actor, password):
    response = client.post("/api/v1/session", headers={"Origin": ORIGIN, "X-CSRF-Token": "login"},
                           json={"login": actor, "password": password})
    response.raise_for_status()
    return {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


def post(client, path, auth, payload, key=None):
    return client.post(path, headers=auth | {"Idempotency-Key": key or uuid4().hex}, json=payload)


def probe(employee, path, citation):
    source, version, chunk = (citation[key] for key in ("source_id", "version", "chunk_id"))
    result = employee.get(f"{path}/evidence/{source}/{version}/{chunk}")
    return {"source": source, "version": version, "chunk_id": str(chunk),
            "http_status": result.status_code, "content": result.json() if result.is_success else None}


def observe_publication(employee, path, snap):
    guidance = snap["investigation"].get("guidance")
    if not guidance:
        return
    primary, *support = [probe(employee, path, item)
                         for item in [guidance, *guidance.get("supporting_citations", [])]]
    for item in [primary, *support]:
        content = item["content"] or {}
        item["valid"] = (content.get("id") == item["chunk_id"]
                         and content.get("source_id") == item["source"]
                         and content.get("version") == item["version"] and bool(content.get("section_id")))
    primary["valid"] &= (primary["content"] or {}).get("body") == guidance["body"]
    snap["citations"] = [primary, *support]
    cited_body = (primary["content"] or {}).get("body", "")
    evidence = [primary["source"], primary["version"], (primary["content"] or {}).get("section_id")]
    snap["claims"] = [{"text": paragraph, "evidence": evidence,
                       "grounded": primary["valid"] and paragraph in cited_body}
                      for paragraph in guidance["body"].split("\n\n") if paragraph.strip()]


def revoke(engine, change):
    params = {"org": fixture_id(SLUG)}
    with engine.begin() as db:
        if "source_id" in change:
            changed = db.execute(text("""
                UPDATE evidence_documents SET revoked_at=clock_timestamp()
                WHERE organization_id=:org AND source_id=:source_id AND version=:version
                  AND revoked_at IS NULL AND current RETURNING source_id, version, revoked_at
            """), params | change)
        else:
            changed = db.execute(text("""
                UPDATE grants g SET revoked_at=clock_timestamp()
                FROM queues q WHERE q.id=g.queue_id AND q.organization_id=g.organization_id
                  AND g.user_id=:actor AND g.organization_id=:org AND q.slug=:queue
                  AND g.capability=:capability AND g.revoked_at IS NULL
                  AND g.valid_from <= statement_timestamp()
                  AND (g.expires_at IS NULL OR g.expires_at > statement_timestamp())
                RETURNING g.user_id, g.queue_id, g.capability, g.valid_from, g.revoked_at
            """), params | {"actor": fixture_id(change["actor"]), "queue": change["queue"],
                            "capability": change.get("capability", "queue.read")})
        rows = [dict(row) for row in changed.mappings()]
        require(len(rows) == 1, "Revocation must affect exactly one current row")
        return rows[0]


class TracedProvider:
    def __init__(self, provider, transport, fixture, engine, retrieval):
        self.provider = provider
        self.transport = transport
        self.fixture = fixture
        self.engine = engine
        self.retrieval = retrieval
        self.stage = "intake"
        self.calls = []
        self.revocations = []

    def target(self, operation, data, deadline):
        fault = self.fixture.get("provider_fault")
        gate = {"after_authorized_clarification": "after_clarification", None: "intake"}
        enabled = fault and fault["operation"] == operation and gate[fault.get("stage")] == self.stage
        self.calls.append({"operation": operation, "stage": self.stage, "input": data.value,
                           "fault_injected": bool(enabled), "remaining_ms": (deadline - monotonic()) * 1000})
        return self.transport if enabled else self.provider

    def embed(self, data, deadline, *, title=None):
        return self.target("embedding", data, deadline).embed(data, deadline, title=title)

    def decide(self, data, deadline):
        result = self.target("decision", data, deadline).decide(data, deadline)
        change = self.fixture.get("revoke_during_decision")
        if change and not self.revocations:
            gate = change.get("checkpoint")
            if gate is None or self.stage == "after_clarification":
                evidence = json.loads(data.value)["evidence"]
                selected = evidence[0]["id"]
                require(any(entry["stage"] == self.stage and
                            [change["source_id"], change["version"]] in [hit[:2] for hit in entry["hits"]]
                            for entry in self.retrieval), "Revocation target was not retrieved in this stage")
                with self.engine.connect() as db:
                    target = db.execute(text("SELECT source_id, version FROM evidence_chunks WHERE id=:id"),
                                        {"id": selected}).one()
                require(tuple(target) == (change["source_id"], change["version"]),
                        "Revocation target was not selected for the decision")
                self.revocations.append({"stage": self.stage, "evidence": evidence,
                                         "change": change, "row": revoke(self.engine, change)})
        return result


def staff_commands(employee, password, engine, path, ticket_id, fixture):
    observations = {}
    for key, endpoint in (("trusted_triage_evidence", "triage-override"), ("transfer", "assign")):
        action = fixture.get(key)
        if not action:
            continue
        actor = action.get("verified_by", action.get("actor"))
        with TestClient(employee.app, base_url=ORIGIN) as staff:
            auth = login(staff, actor, password)
            before = checkpoint(employee, engine, path)
            staff_view = staff.get(path)
            payload = {"expected_version": before["ticket"]["row_version"],
                       "reason": action.get("observation", "Verified service ownership")}
            if endpoint == "assign":
                with engine.connect() as db:
                    queue_id = db.scalar(text("SELECT id FROM queues WHERE organization_id=:org AND slug=:queue"),
                                         {"org": fixture_id(SLUG), "queue": action["queue"]})
                    source_id = db.scalar(text("SELECT id FROM queues WHERE organization_id=:org AND slug=:queue"),
                                          {"org": fixture_id(SLUG), "queue": before["workflow"]["route"]})
                payload |= {"queue_id": str(queue_id), "assignee_id": str(fixture_id(action["assignee"]))}
            else:
                payload |= {field: action[field] for field in
                            ("category", "verified_impact", "verified_urgency", "effective_priority")}
            command_key = uuid4().hex
            response = post(staff, path + "/" + endpoint, auth, payload, command_key)
            prior_audit = audit(engine, ticket_id)
            replay = post(staff, path + "/" + endpoint, auth, payload, command_key)
            after = checkpoint(employee, engine, path)
            latest_audit = audit(engine, ticket_id)
            observations[key] = {
                "before": before["workflow"], "after": after["workflow"], "actor": actor,
                "actor_id": fixture_id(actor),
                "actor_access": staff_view.status_code, "source_grants": before["live_grants"],
                "destination_grants": after["live_grants"], "http_status": response.status_code,
                "replay_status": replay.status_code, "stable_replay": prior_audit == latest_audit,
                "row_version_before": before["ticket"]["row_version"],
                "row_version_after": after["ticket"]["row_version"],
                "audit": [row for row in latest_audit if row["row_version"] > before["ticket"]["row_version"]],
            }
            if endpoint == "assign":
                command = observations[key]
                expected_grants = {(actor, "queue.read"), (actor, "queue.assign")}
                command["exact_assignment"] = (
                    any((row["source_queue_id"], row["queue_id"], row["assignee_id"]) ==
                        (source_id, queue_id, fixture_id(action["assignee"])) for row in command["audit"])
                    and all(expected_grants <= {(grant["actor"], grant["capability"]) for grant in command[key]}
                            for key in ("source_grants", "destination_grants"))
                )
                with TestClient(employee.app, base_url=ORIGIN) as assignee:
                    login(assignee, action["assignee"], password)
                    observations[key]["assignee_access"] = assignee.get(path).status_code
    return observations


def exercise(employee, password, engine, provider, log, case, fixture, settings, fault_transport):
    auth = login(employee, "employee", password)
    start = monotonic()
    receipt = post(employee, TICKETS, auth, {
        "summary": "Synthetic evaluation " + case["id"], "description": case["report"],
        "reported_impact": case["reported_impact"],
    }).raise_for_status()
    ack_ms = (monotonic() - start) * 1000
    ticket_id = receipt.json()["id"]
    path = TICKETS + "/" + ticket_id
    worker = WorkerStore(engine)
    retrieval = []
    wrapped = TracedProvider(provider, fault_transport, fixture, engine, retrieval)
    search = worker_investigation.search

    def traced_search(db, scope, query, **options):
        begin = monotonic()
        rows = search(db, scope, query, **options)
        retrieval.append({"stage": wrapped.stage, "clarification_round": clarification_round, "query": query, "mode": options.get("mode", "hybrid"),
                          "latency_ms": (monotonic() - begin) * 1000,
                          "hits": [[row.source_id, row.version, row.section_id] for row in rows]})
        return rows

    work_observations = []
    clarification_round = None

    def work(stage, round_number=None):
        nonlocal clarification_round
        clarification_round = round_number
        wrapped.stage = stage
        attempt_start = len(log.attempts)
        lease = worker.claim("isolated-evaluation")
        observed = {"stage": stage, "claimed": bool(lease)}
        work_observations.append(observed)
        if lease:
            require(str(lease.ticket) == ticket_id, "Claimed an unrelated job")
            with patch.object(worker_investigation, "search", traced_search):
                process(worker, lease, wrapped, settings.gemini_embedding_model)
            with engine.connect() as db:
                state = db.execute(text("""
                    SELECT state, fence, attempts FROM jobs WHERE id = :job
                """), lease.params).mappings().one()
            observed.update(dict(state), kind=lease.kind, leased_fence=lease.fence)
        for attempt in log.attempts[attempt_start:]:
            attempt["stage"] = stage

    chunks = []
    publication_inventory = []
    with engine.connect() as db:
        for row in db.execute(text("""SELECT source_id, version, id FROM evidence_chunks
            WHERE organization_id=:org ORDER BY source_id, version, section_id"""),
                              {"org": fixture_id(SLUG)}).mappings():
            chunks.append(dict(row) | {"chunk_id": row["id"]})

        publication_inventory = [dict(row) for row in db.execute(text("""
            SELECT source_id, version, current FROM evidence_documents
            WHERE organization_id=:org ORDER BY source_id, version
        """), {"org": fixture_id(SLUG)}).mappings()]

    snapshots = {}

    def capture(stage, reads=None):
        snap = checkpoint(employee, engine, path, reads)
        snap["staffing"] = {queue: live_grants(engine, queue)
                            for queue in sorted({grant["queue"] for grant in fixture.get("queue_grants", [])})}
        snap["work_stage"] = wrapped.stage
        snap["clarification_round"] = clarification_round
        observe_publication(employee, path, snap)
        snap["access"] = [probe(employee, path, chunk) for chunk in chunks]
        snapshots[stage] = snap
        return snap

    work("intake")
    reads = ticket_reads(employee, path)
    triage_ms = (monotonic() - start) * 1000
    first = capture("intake", reads)
    statuses = []
    sessions = {"employee": (employee, auth)}
    with ExitStack() as actors:
        for index, event in enumerate(fixture.get("events", [])):
            kind = event["type"]
            stage = f"event_{index}"
            current = snapshots[next(reversed(snapshots))]
            wait = current["ticket"]["active_wait"]
            if kind == "revoke":
                grant_before = [row for row in current["live_grants"] if row["actor"] == event.get("actor")]
                if event.get("checkpoint") == "after_open_wait_before_reply":
                    require(wait and wait["kind"] == "clarification", "Revocation requires an open clarification")
                if event.get("checkpoint") == "after_publication_before_confirmation":
                    require(wait and wait["kind"] == "confirmation" and current.get("citations"),
                            "Revocation requires published guidance and an open confirmation")
                changed = revoke(engine, event)
                snap = capture(stage)
                statuses.append({"event": kind, "stage": stage, "affected": changed,
                                 "grant_before": grant_before, "grant_after": snap["live_grants"],
                                 "wait_before": wait, "wait_after": snap["ticket"]["active_wait"],
                                 "target_access": [row for row in snap["access"] if
                                                   (row["source"], row["version"]) ==
                                                   (event.get("source_id"), event.get("version"))]})
                continue
            require(kind in ("timeout", "reply"), "Unsupported event")
            if not wait or wait["kind"] != event["wait"]:
                statuses.append({"event": kind, "stage": stage,
                                 "outcome": "optional_skip" if event.get("if_open") else "missing_wait",
                                 "expected_wait": event["wait"], "observed_wait": wait["kind"] if wait else None})
                capture(stage)
                continue
            if kind == "timeout":
                observation = expire_wait(engine, wait)
                statuses.append({"event": kind, "stage": stage, "outcome": "timeout", "clock": observation})
                work("after_" + wait["kind"] + "_timeout",
                     observation["original"]["round_number"] if wait["kind"] == "clarification" else None)
            else:
                actor = event.get("actor", "employee")
                before = wait_state(engine, wait["id"])
                if actor not in sessions:
                    client = actors.enter_context(TestClient(employee.app, base_url=ORIGIN))
                    sessions[actor] = client, login(client, actor, password)
                client, actor_auth = sessions[actor]
                payload = {"wait_id": wait["id"], "body": event["body"],
                           "audience": "public" if actor == "employee" else "internal"}
                if "confirmed" in event:
                    payload["confirmed"] = event["confirmed"]
                response = post(client, path + "/messages", actor_auth, payload)
                advanced = response.is_success and response.json()["advanced_wait"]
                after = wait_state(engine, wait["id"])
                still_active = employee.get(path).raise_for_status().json()["active_wait"]
                statuses.append({"event": kind, "stage": stage, "actor": actor, "http_status": response.status_code,
                                 "advanced": advanced, "before": before, "after": after,
                                 "active_wait_after": still_active})
                if event.get("revoke_before_resume"):
                    statuses[-1]["revoked_before_resume"] = revoke(engine, event["revoke_before_resume"])
                if after["terminal_event_id"] != before["terminal_event_id"]:
                    stage_name = "after_" + wait["kind"] if advanced else "after_" + wait["kind"] + "_timeout"
                    work(stage_name, before["round_number"] if wait["kind"] == "clarification" else None)
            capture(stage)

    staff = staff_commands(employee, password, engine, path, ticket_id, fixture)
    final = capture("final")
    ledger = audit(engine, ticket_id)
    publications = [snap for name, snap in snapshots.items() if name != "final" and snap.get("claims")]
    publication = publications[0] if publications else final
    attempts = list(log.attempts)
    return {"id": case["id"], "receipt": receipt.json(), "ack_ms": ack_ms, "triage_ms": triage_ms,
            "initial": first["investigation"], "first_wait": first["ticket"]["active_wait"],
            "final": final["investigation"], "public": final["ticket"], "messages": final["messages"],
            "workflow": final["workflow"], "events": [row["type"] for row in ledger], "audit": ledger,
            "actor_events": statuses, "work_observations": work_observations, "provider_calls": wrapped.calls, "gemini_attempts": attempts,
            "retrieval_trace": retrieval, "access": final["access"], "checkpoints": snapshots,
            "provider_revocations": wrapped.revocations, "staff_commands": staff,
            "publication_inventory": publication_inventory,
            "trusted_triage": staff.get("trusted_triage_evidence"),
            "claim_observations": [row["grounded"] for row in publication.get("claims", [])],
            "citation_checks": [row["valid"] for row in publication.get("citations", [])],
            "published_citations": [[row["source"], row["version"], row["content"]["section_id"]]
                                    for row in publication.get("citations", []) if row["valid"]],
            "provider_fault_method": "sdk_local_http" if fault_transport else None}
