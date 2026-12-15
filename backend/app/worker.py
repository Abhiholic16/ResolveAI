"""Run the bounded, provider-free intake graph from the PostgreSQL job queue."""

import json
import logging
import signal
from pathlib import Path
from threading import Event, Thread
from time import monotonic
from typing import TypedDict
from uuid import uuid4, uuid5

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.ai_provider import GeminiProvider
from app.database import DatabaseReadiness, make_engine
from app.human_waits import QUESTION, expire_due
from app.settings import Settings
from app.knowledge_worker import process_knowledge
from app.worker_checkpoint import FencedSaver
from app.worker_investigation import confirm, continuation_wait, investigate
from app.worker_store import BudgetExceeded, InvalidProjection, Lease, LeaseLost, WorkerStore

logger = logging.getLogger(__name__)


class IntakeState(TypedDict, total=False):
    intake_recorded: bool
    clarification_outcome: str


def run_intake(store: WorkerStore, lease: Lease):
    with store.fenced(lease) as db:
        recorded = store.watermark(db, lease) == 1
        clarify, outcome = store.clarification(db, lease)
    wait_id = uuid5(lease.run, 'clarification')
    graph = StateGraph(IntakeState)

    def record_intake(_: IntakeState) -> IntakeState:
        store.record_intake(lease)
        return {"intake_recorded": True}

    def confirm_intake(state: IntakeState) -> IntakeState:
        if not state["intake_recorded"]:
            raise InvalidProjection
        return {}

    def next_node(state: IntakeState):
        return "confirm_intake" if state["intake_recorded"] else "record_intake"

    graph.add_node("record_intake", record_intake)
    graph.add_node("confirm_intake", confirm_intake)
    graph.add_conditional_edges(START, next_node, ["record_intake", "confirm_intake"])
    graph.add_edge("record_intake", "confirm_intake")
    if clarify:
        def request_clarification(_: IntakeState) -> IntakeState:
            result = interrupt({"wait_id": str(wait_id), "question": QUESTION})
            if result not in ("reply", "timeout"):
                raise InvalidProjection
            return {"clarification_outcome": result}

        graph.add_node("clarify", request_clarification)
        graph.add_edge("confirm_intake", "clarify")
        graph.add_edge("clarify", END)
    else:
        graph.add_edge("confirm_intake", END)

    compiled = graph.compile(checkpointer=FencedSaver(store, lease, int(recorded)))
    config = {"configurable": {"thread_id": str(lease.run)}, "recursion_limit": 24}
    # A new fence rebuilds the interrupt from the committed ledger and wait identity.
    # Prior-fence projections and pending writes never authorize a node or effect.
    result = compiled.invoke({"intake_recorded": recorded}, config, durability="sync")
    if clarify and not result.get("__interrupt__"):
        raise InvalidProjection
    if outcome is not None:
        resumed = compiled.invoke(Command(resume=outcome), config, durability="sync")
        if resumed.get("clarification_outcome") != outcome:
            raise InvalidProjection
    elif clarify:
        return wait_id



class InvestigationState(TypedDict):
    ledger_watermark: int


def run_investigation(store, lease, provider, embedding_model):
    with store.fenced(lease) as db:
        watermark = store.watermark(db, lease)
        wait = continuation_wait(db, lease) if lease.kind == "continuation" else None
        sequence = 2
        if wait and wait["kind"] == "clarification":
            sequence = wait["round_number"] + 2
        elif wait:
            rounds = db.scalar(text("""
                SELECT count(*) FROM human_waits WHERE run_id = :run AND kind = 'clarification'
            """), lease.params)
            sequence = rounds + 3
    graph = StateGraph(InvestigationState)

    def record(_: InvestigationState):
        store.record_intake(lease)
        return {"ledger_watermark": 1}

    def evaluate(_: InvestigationState):
        return {"ledger_watermark": investigate(store, lease, provider, embedding_model, sequence)}

    def confirm_outcome(_: InvestigationState):
        return {"ledger_watermark": confirm(store, lease, sequence)}

    if wait and wait["kind"] == "confirmation":
        graph.add_node("confirm", confirm_outcome)
        graph.add_edge(START, "confirm")
        graph.add_edge("confirm", END)
    else:
        graph.add_node("evaluate", evaluate)
        if watermark == 0:
            graph.add_node("record", record)
            graph.add_edge(START, "record")
            graph.add_edge("record", "evaluate")
        else:
            graph.add_edge(START, "evaluate")
        graph.add_edge("evaluate", END)
    compiled = graph.compile(checkpointer=FencedSaver(store, lease, watermark))
    compiled.invoke({"ledger_watermark": watermark}, {"configurable": {"thread_id": str(lease.run)},
                                                        "recursion_limit": 24}, durability="sync")


def log(event: str, **fields):
    logger.info(json.dumps({"event": event, **fields}, default=str))


def process(store: WorkerStore, lease: Lease, provider=None, embedding_model="gemini-embedding-2"):
    identifiers = {"job_id": lease.job, "run_id": lease.run, "fence": lease.fence,
                   "attempt": lease.attempts, "worker_id": lease.owner}
    log("job_claimed", **identifiers)
    renewal_stop = Event()

    def renew():
        while not renewal_stop.wait(store.lease_seconds / 3):
            try:
                store.heartbeat(lease.owner, lease)
            except (LeaseLost, SQLAlchemyError) as error:
                lease.interrupted.set()
                log("lease_renewal_stopped", error_type=type(error).__name__, **identifiers)
                return

    renewal = Thread(target=renew, daemon=True)
    try:
        store.heartbeat(lease.owner, lease)
        renewal.start()
        with store.fenced(lease) as db:
            exhausted = lease.attempts > store.max_attempts + store.watermark(db, lease)
        if exhausted:
            result = store.finish(lease, "attempts_exhausted", permanent=True)
        else:
            try:
                if store.budget_remaining(lease) <= 0:
                    raise BudgetExceeded
                wait_id = None
                if lease.graph_version == "phase3-v1":
                    run_investigation(store, lease, provider, embedding_model)
                else:
                    wait_id = run_intake(store, lease)
                if store.budget_remaining(lease) <= 0:
                    raise BudgetExceeded
            except BudgetExceeded:
                result = store.finish(lease, 'budget_exhausted', permanent=True)
            except InvalidProjection:
                result = store.finish(lease, "invalid_projection", permanent=True)
            except (LeaseLost, SQLAlchemyError):
                raise
            except Exception as error:
                log("job_error", error_type=type(error).__name__, **identifiers)
                result = store.finish(lease, "workflow_error", permanent=lease.attempts > store.max_attempts)
            else:
                result = store.finish(lease, wait_id=wait_id)
        log("job_finished", state=result, **identifiers)
    except LeaseLost:
        log("job_fenced", **identifiers)
    finally:
        renewal_stop.set()
        if renewal.ident is not None:
            renewal.join()


HEARTBEAT_ID = Path("/tmp/resolveai-worker-id")


def healthcheck():
    owner = HEARTBEAT_ID.read_text()
    engine = make_engine(Settings())
    with engine.connect() as db:
        return bool(db.scalar(text("""
            SELECT EXISTS (SELECT 1 FROM worker_heartbeats WHERE worker_id = :owner
                AND last_seen_at > clock_timestamp() - interval '20 seconds')
        """), {"owner": owner}))


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("alembic.runtime.migration").setLevel(logging.WARNING)
    settings = Settings()
    engine = make_engine(settings)
    store = WorkerStore(
        engine, demo_clarification=settings.demo_clarification_enabled,
        unfamiliar_service_diagnostics=settings.unfamiliar_service_diagnostics_enabled,
        synthetic_semantic_intake=settings.synthetic_semantic_intake_enabled,
    )
    provider = GeminiProvider(settings) if settings.gemini_api_key else None
    readiness = DatabaseReadiness(engine)
    stopping = Event()
    owner = str(uuid4())
    HEARTBEAT_ID.write_text(owner)

    def stop(*_):
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log("worker_started", worker_id=owner, paused=settings.worker_paused)
    next_retention = 0.0
    try:
        while not stopping.is_set():
            try:
                if readiness.is_ready():
                    store.heartbeat(owner)
                    if not stopping.is_set() and not settings.worker_paused:
                        expire_due(engine)
                        if monotonic() >= next_retention:
                            store.retain()
                            next_retention = monotonic() + 3600
                        lease = store.claim(owner)
                        if lease:
                            process(store, lease, provider, settings.gemini_embedding_model)
                            continue
                        if provider:
                            process_knowledge(engine, provider, settings.gemini_embedding_model,
                                              learn=settings.synthetic_knowledge_learning_enabled,
                                              organization=settings.auth_organization)
            except SQLAlchemyError as error:
                log("worker_database_unavailable", worker_id=owner, error_type=type(error).__name__)
            stopping.wait(settings.worker_poll_seconds)
    finally:
        HEARTBEAT_ID.unlink(missing_ok=True)
        if provider is not None:
            provider.close()
        engine.dispose()
        log("worker_stopped", worker_id=owner)


if __name__ == "__main__":
    main()
