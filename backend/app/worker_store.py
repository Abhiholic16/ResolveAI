"""Short PostgreSQL transactions for intake job ownership and effects."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Event
from uuid import UUID

from sqlalchemy import Engine, text

from app.human_waits import DEMO_SUMMARY, open_wait


class LeaseLost(Exception):
    """The job no longer authorizes this attempt."""


class BudgetExceeded(Exception):
    """The deterministic run exhausted its active execution budget."""


class InvalidProjection(Exception):
    """A workflow projection disagrees with its durable step ledger."""


@dataclass(frozen=True)
class Lease:
    job: UUID
    run: UUID
    ticket: UUID
    organization: UUID
    owner: str
    fence: int
    attempts: int
    kind: str = "intake"
    graph_version: str = "1.3"
    interrupted: Event = field(default_factory=Event, compare=False, repr=False)

    @property
    def params(self):
        return {name: getattr(self, name) for name in (
            "job", "run", "ticket", "organization", "owner", "fence", "attempts", "kind", "graph_version",
        )}


class WorkerStore:
    def __init__(
        self, engine: Engine, lease_seconds: int = 30, max_attempts: int = 3, *,
        demo_clarification: bool = False, unfamiliar_service_diagnostics: bool = False,
        synthetic_semantic_intake: bool = False,
    ):
        self.engine = engine
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.demo_clarification = demo_clarification
        self.unfamiliar_service_diagnostics = unfamiliar_service_diagnostics
        self.synthetic_semantic_intake = synthetic_semantic_intake

    def claim(self, owner: str) -> Lease | None:
        with self.engine.begin() as db:
            row = db.execute(text("""
                WITH candidate AS (
                    SELECT id FROM jobs
                    WHERE kind IN ('intake', 'continuation') AND (
                        (state IN ('queued', 'retry_scheduled') AND available_at <= clock_timestamp())
                        OR (state = 'running' AND lease_expires_at <= clock_timestamp())
                    )
                    ORDER BY available_at, id
                    LIMIT 1 FOR UPDATE SKIP LOCKED
                )
                UPDATE jobs AS job SET state = 'running', lease_owner = :owner,
                    lease_expires_at = clock_timestamp() + make_interval(secs => :seconds),
                    fence = (SELECT max(previous.fence) + 1 FROM jobs previous WHERE previous.run_id = job.run_id),
                    attempts = attempts + 1,
                    attempt_started_at = clock_timestamp() - CASE
                        WHEN job.state = 'running' AND job.attempt_started_at IS NOT NULL THEN
                            least(interval '120 seconds', greatest(interval '0 seconds',
                                job.lease_expires_at - job.attempt_started_at))
                        ELSE interval '0 seconds' END
                FROM candidate WHERE job.id = candidate.id
                RETURNING job.id AS job, run_id AS run, ticket_id AS ticket,
                    organization_id AS organization, lease_owner AS owner, fence, attempts, kind,
                    (SELECT graph_version FROM workflow_runs WHERE id = job.run_id)
            """), {"owner": owner, "seconds": self.lease_seconds}).mappings().one_or_none()
            return Lease(**row) if row else None

    @contextmanager
    def fenced(self, lease: Lease, *, lock_policy=False):
        if lease.interrupted.is_set():
            raise LeaseLost
        with self.engine.begin() as db:
            params = lease.params
            if lock_policy:
                db.execute(text("SELECT id FROM organizations WHERE id = :organization FOR UPDATE"), params)
            generation = db.scalar(text("""
                SELECT generation FROM tickets WHERE id = :ticket AND organization_id = :organization
                FOR UPDATE
            """), params)
            run_generation = db.scalar(text("""
                SELECT generation FROM workflow_runs
                WHERE id = :run AND ticket_id = :ticket AND organization_id = :organization
                    AND state = 'active' AND graph_version = :graph_version
                FOR UPDATE
            """), params)
            expiry = db.scalar(text("""
                SELECT lease_expires_at FROM jobs WHERE id = :job AND run_id = :run AND ticket_id = :ticket
                    AND organization_id = :organization AND kind = :kind
                    AND state = 'running' AND lease_owner = :owner AND fence = :fence
                FOR UPDATE
            """), params)
            now = db.scalar(text("SELECT clock_timestamp()"))
            if generation is None or generation != run_generation or expiry is None or expiry <= now or lease.interrupted.is_set():
                raise LeaseLost
            yield db

    def heartbeat(self, owner: str, lease: Lease | None = None):
        with self.engine.begin() as db:
            db.execute(text("""
                INSERT INTO worker_heartbeats VALUES (:owner, clock_timestamp())
                ON CONFLICT (worker_id) DO UPDATE SET last_seen_at = EXCLUDED.last_seen_at
            """), {"owner": owner})
        if lease is not None:
            with self.fenced(lease) as db:
                db.execute(text("""
                    UPDATE jobs SET lease_expires_at = clock_timestamp() + make_interval(secs => :seconds)
                    WHERE id = :job
                """), {**lease.params, "seconds": self.lease_seconds})

    @staticmethod
    def watermark(db, lease: Lease) -> int:
        return db.scalar(text("""
            SELECT coalesce(max(sequence), 0) FROM step_executions WHERE run_id = :run
        """), lease.params)

    def record_intake(self, lease: Lease):
        with self.fenced(lease) as db:
            inserted = db.scalar(text("""
                INSERT INTO step_executions (run_id, step_key, sequence, outcome, next_node)
                VALUES (:run, 'record_intake', 1, 'intake_recorded', 'confirm_intake')
                ON CONFLICT (run_id, step_key) DO NOTHING
                RETURNING sequence
            """), lease.params)
            if inserted:
                db.execute(text("""
                    UPDATE workflow_runs SET node_visits = node_visits + 1 WHERE id = :run
                """), lease.params)

    def clarification(self, db, lease):
        if lease.kind == "continuation":
            outcome = db.scalar(text("""
                SELECT w.outcome FROM human_waits w JOIN jobs j ON j.event_id = w.terminal_event_id
                JOIN tickets t ON t.id = w.ticket_id
                WHERE j.id = :job AND w.run_id = :run AND w.ticket_id = :ticket
                    AND w.generation = t.generation AND w.outcome IN ('reply','timeout')
            """), lease.params)
            if outcome is None:
                raise InvalidProjection
            return True, outcome
        enabled = self.demo_clarification and db.scalar(text("""
            SELECT EXISTS (SELECT 1 FROM tickets t JOIN organizations o ON o.id = t.organization_id
                WHERE t.id = :ticket AND t.status = 'submitted' AND t.summary = :summary
                    AND o.slug = 'resolveai-demo')
        """), {**lease.params, "summary": DEMO_SUMMARY})
        return bool(enabled), None

    def budget_remaining(self, lease):
        with self.fenced(lease) as db:
            return max(0, db.scalar(text("""
                SELECT 120 - r.active_ms / 1000.0
                    - extract(epoch FROM clock_timestamp() - j.attempt_started_at)
                FROM workflow_runs r JOIN jobs j ON j.run_id = r.id WHERE j.id = :job
            """), lease.params))

    def retain(self):
        with self.engine.begin() as db:
            db.execute(text("""
                DELETE FROM worker_heartbeats WHERE worker_id IN (
                    SELECT worker_id FROM worker_heartbeats
                    WHERE last_seen_at < clock_timestamp() - interval '7 days'
                    LIMIT 500 FOR UPDATE SKIP LOCKED
                )
            """))
            db.execute(text("""
                WITH eligible AS (
                    SELECT r.id FROM workflow_runs r
                    WHERE r.state IN ('completed','escalated','failed','cancelled')
                        AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.run_id = r.id
                            AND j.state IN ('queued','retry_scheduled','running'))
                        AND NOT EXISTS (SELECT 1 FROM human_waits w WHERE w.run_id = r.id AND w.outcome IS NULL)
                        AND EXISTS (SELECT 1 FROM graph_checkpoints c WHERE c.run_id = r.id)
                        AND NOT EXISTS (SELECT 1 FROM graph_checkpoints c WHERE c.run_id = r.id
                            AND c.created_at >= clock_timestamp() - interval '30 days')
                    LIMIT 25 FOR UPDATE SKIP LOCKED
                ), writes AS (
                    DELETE FROM graph_pending_writes WHERE run_id IN (SELECT id FROM eligible)
                )
                DELETE FROM graph_checkpoints WHERE run_id IN (SELECT id FROM eligible)
            """))

    def finish(self, lease: Lease, error: str | None = None, *, permanent: bool = False,
               wait_id: UUID | None = None) -> str:
        from app.worker_investigation import finish_investigation

        with self.fenced(lease, lock_policy=lease.graph_version == "phase3-v1") as db:
            params = lease.params
            reason = error
            if lease.graph_version == "phase3-v1" and (error is None or permanent or lease.attempts >= self.max_attempts):
                state = "succeeded" if error is None else "failed"
                run_state, reason = finish_investigation(db, lease, error)
            elif error is None:
                if self.watermark(db, lease) != 1:
                    raise InvalidProjection
                state = "succeeded"
                if wait_id is not None:
                    open_wait(db, lease, wait_id)
                    run_state = "waiting_for_clarification"
                elif lease.kind == "continuation":
                    run_state = "escalated"
                    db.execute(text("""
                        INSERT INTO step_executions (run_id, step_key, sequence, outcome, next_node)
                        VALUES (:run, 'resume_clarification', 2, 'manual_handoff', '__end__')
                    """), params)
                else:
                    run_state = "completed"
            elif permanent or lease.attempts >= self.max_attempts:
                state, run_state = "failed", "escalated" if error == "budget_exhausted" else "failed"
            else:
                state, run_state = "retry_scheduled", "active"
            delay = 2 ** min(lease.attempts, 6)
            db.execute(text("""
                UPDATE workflow_runs r SET active_ms = least(120000, active_ms + greatest(0,
                    (1000 * extract(epoch FROM clock_timestamp() - j.attempt_started_at))::bigint)
                    + :retry_ms), node_visits = node_visits + :completed_resume
                FROM jobs j WHERE r.id = j.run_id AND j.id = :job
            """), {**params, "retry_ms": delay * 1000 if state == "retry_scheduled" else 0,
                   "completed_resume": int(state == "succeeded" and lease.kind == "continuation" and lease.graph_version == "1.3")})
            db.execute(text("""
                UPDATE jobs SET attempt_started_at = NULL, state = :state, last_error = :error, lease_owner = NULL,
                    lease_expires_at = NULL, available_at = CASE WHEN :state = 'retry_scheduled'
                        THEN clock_timestamp() + make_interval(secs => :delay) ELSE available_at END
                WHERE id = :job
            """), {**params, "state": state, "error": error,
                   "delay": delay})
            db.execute(text("""
                UPDATE workflow_runs SET state = :state, terminal_reason = :reason WHERE id = :run
            """), {**params, "state": run_state, "reason": reason or ("clarification_handoff" if lease.kind == "continuation" and lease.graph_version == "1.3" else None)})
            return state
