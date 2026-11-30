"""Run the bounded, provider-free intake graph from the PostgreSQL job queue."""

import json
import logging
import signal
from pathlib import Path
from threading import Event
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import DatabaseReadiness, make_engine
from app.settings import Settings
from app.worker_checkpoint import FencedSaver
from app.worker_store import InvalidProjection, Lease, LeaseLost, WorkerStore

logger = logging.getLogger(__name__)


class IntakeState(TypedDict, total=False):
    intake_recorded: bool


def run_intake(store: WorkerStore, lease: Lease):
    with store.fenced(lease) as db:
        recorded = store.watermark(db, lease) == 1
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
    graph.add_edge("confirm_intake", END)
    graph.compile(checkpointer=FencedSaver(store, lease, int(recorded))).invoke(
        {"intake_recorded": recorded},
        {"configurable": {"thread_id": str(lease.run)}, "recursion_limit": 5},
        durability="sync",
    )


def log(event: str, **fields):
    logger.info(json.dumps({"event": event, **fields}, default=str))


def process(store: WorkerStore, lease: Lease):
    identifiers = {"job_id": lease.job, "run_id": lease.run, "fence": lease.fence,
                   "attempt": lease.attempts, "worker_id": lease.owner}
    log("job_claimed", **identifiers)
    try:
        store.heartbeat(lease.owner, lease)
        with store.fenced(lease) as db:
            exhausted = lease.attempts > store.max_attempts + store.watermark(db, lease)
        if exhausted:
            result = store.finish(lease, "attempts_exhausted", permanent=True)
        else:
            try:
                run_intake(store, lease)
            except InvalidProjection:
                result = store.finish(lease, "invalid_projection", permanent=True)
            except (LeaseLost, SQLAlchemyError):
                raise
            except Exception as error:
                log("job_error", error_type=type(error).__name__, **identifiers)
                result = store.finish(lease, "workflow_error", permanent=lease.attempts > store.max_attempts)
            else:
                result = store.finish(lease)
        log("job_finished", state=result, **identifiers)
    except LeaseLost:
        log("job_fenced", **identifiers)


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
    store = WorkerStore(engine)
    readiness = DatabaseReadiness(engine)
    stopping = Event()
    owner = str(uuid4())
    HEARTBEAT_ID.write_text(owner)

    def stop(*_):
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log("worker_started", worker_id=owner, paused=settings.worker_paused)
    try:
        while not stopping.is_set():
            try:
                if readiness.is_ready():
                    store.heartbeat(owner)
                    if not stopping.is_set() and not settings.worker_paused:
                        lease = store.claim(owner)
                        if lease:
                            process(store, lease)
                            continue
            except SQLAlchemyError as error:
                log("worker_database_unavailable", worker_id=owner, error_type=type(error).__name__)
            stopping.wait(settings.worker_poll_seconds)
    finally:
        HEARTBEAT_ID.unlink(missing_ok=True)
        engine.dispose()
        log("worker_stopped", worker_id=owner)


if __name__ == "__main__":
    main()
