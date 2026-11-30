"""Short PostgreSQL transactions for intake job ownership and effects."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from uuid import UUID

from sqlalchemy import Engine, text


class LeaseLost(Exception):
    """The job no longer authorizes this attempt."""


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

    @property
    def params(self):
        return asdict(self)


class WorkerStore:
    def __init__(self, engine: Engine, lease_seconds: int = 30, max_attempts: int = 3):
        self.engine = engine
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts

    def claim(self, owner: str) -> Lease | None:
        with self.engine.begin() as db:
            row = db.execute(text("""
                WITH candidate AS (
                    SELECT id FROM jobs
                    WHERE kind = 'intake' AND (
                        (state IN ('queued', 'retry_scheduled') AND available_at <= clock_timestamp())
                        OR (state = 'running' AND lease_expires_at <= clock_timestamp())
                    )
                    ORDER BY available_at, id
                    LIMIT 1 FOR UPDATE SKIP LOCKED
                )
                UPDATE jobs AS job SET state = 'running', lease_owner = :owner,
                    lease_expires_at = clock_timestamp() + make_interval(secs => :seconds),
                    fence = fence + 1, attempts = attempts + 1
                FROM candidate WHERE job.id = candidate.id
                RETURNING job.id AS job, run_id AS run, ticket_id AS ticket,
                    organization_id AS organization, lease_owner AS owner, fence, attempts
            """), {"owner": owner, "seconds": self.lease_seconds}).mappings().one_or_none()
            return Lease(**row) if row else None

    @contextmanager
    def fenced(self, lease: Lease):
        with self.engine.begin() as db:
            params = lease.params
            generation = db.scalar(text("""
                SELECT generation FROM tickets WHERE id = :ticket AND organization_id = :organization
                FOR UPDATE
            """), params)
            run_generation = db.scalar(text("""
                SELECT generation FROM workflow_runs
                WHERE id = :run AND ticket_id = :ticket AND organization_id = :organization
                    AND state = 'active' AND graph_version = '1.3'
                FOR UPDATE
            """), params)
            expiry = db.scalar(text("""
                SELECT lease_expires_at FROM jobs WHERE id = :job AND run_id = :run AND ticket_id = :ticket
                    AND organization_id = :organization AND kind = 'intake'
                    AND state = 'running' AND lease_owner = :owner AND fence = :fence
                FOR UPDATE
            """), params)
            now = db.scalar(text("SELECT clock_timestamp()"))
            if generation is None or generation != run_generation or expiry is None or expiry <= now:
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

    def finish(self, lease: Lease, error: str | None = None, *, permanent: bool = False) -> str:
        with self.fenced(lease) as db:
            params = lease.params
            if error is None:
                if self.watermark(db, lease) != 1:
                    raise InvalidProjection
                state, run_state = "succeeded", "completed"
            elif permanent or lease.attempts >= self.max_attempts:
                state, run_state = "failed", "failed"
            else:
                state, run_state = "retry_scheduled", "active"
            db.execute(text("""
                UPDATE jobs SET state = :state, last_error = :error, lease_owner = NULL,
                    lease_expires_at = NULL, available_at = CASE WHEN :state = 'retry_scheduled'
                        THEN clock_timestamp() + make_interval(secs => :delay) ELSE available_at END
                WHERE id = :job
            """), {**params, "state": state, "error": error,
                   "delay": 2 ** min(lease.attempts, 6)})
            db.execute(text("""
                UPDATE workflow_runs SET state = :state, terminal_reason = :reason WHERE id = :run
            """), {**params, "state": run_state, "reason": error if run_state == "failed" else None})
            return state
