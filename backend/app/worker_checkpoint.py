"""Synchronous LangGraph saver for the deterministic intake graph."""

from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple, WRITES_IDX_MAP
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from sqlalchemy import text

from app.worker_store import InvalidProjection

SCHEMA_VERSION = 1


class FencedSaver(BaseCheckpointSaver):
    def __init__(self, store, lease, base_watermark=0):
        super().__init__(serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
        self.store = store
        self.lease = lease
        self.base_watermark = base_watermark

    def params(self, config):
        configurable = config["configurable"]
        if configurable["thread_id"] != str(self.lease.run) or configurable.get("checkpoint_ns", ""):
            raise InvalidProjection
        return {**self.lease.params, "namespace": "", "checkpoint_id": configurable.get("checkpoint_id")}

    def config(self, checkpoint_id):
        return {"configurable": {"thread_id": str(self.lease.run), "checkpoint_ns": "",
                                 "checkpoint_id": checkpoint_id}}

    def get_tuple(self, config):
        params = self.params(config)
        with self.store.fenced(self.lease) as db:
            row = db.execute(text("""
                SELECT * FROM graph_checkpoints
                WHERE run_id = :run AND namespace = :namespace AND fence = :fence
                    AND (CAST(:checkpoint_id AS text) IS NULL OR checkpoint_id = :checkpoint_id)
                ORDER BY checkpoint_id DESC LIMIT 1
            """), params).mappings().one_or_none()
            if row is None:
                return None
            if row["schema_version"] != SCHEMA_VERSION or row["watermark"] != self.store.watermark(db, self.lease):
                raise InvalidProjection
            checkpoint, metadata = self.serde.loads_typed((row["format"], bytes(row["payload"])))
            if self.projected_watermark(checkpoint) != row["watermark"]:
                raise InvalidProjection
            pending = db.execute(text("""
                SELECT task_id, channel, format, payload FROM graph_pending_writes
                WHERE run_id = :run AND namespace = :namespace AND checkpoint_id = :checkpoint_id
                    AND fence = :fence
                ORDER BY task_path, task_id, write_index
            """), {**params, "checkpoint_id": row["checkpoint_id"]}).all()
            return CheckpointTuple(
                self.config(row["checkpoint_id"]), checkpoint, metadata,
                self.config(row["parent_id"]) if row["parent_id"] else None,
                [(task, channel, self.serde.loads_typed((fmt, bytes(payload))))
                 for task, channel, fmt, payload in pending],
            )

    def projected_watermark(self, checkpoint):
        state = checkpoint["channel_values"]
        if self.lease.graph_version == "phase3-v1":
            return state.get("ledger_watermark", self.base_watermark)
        return int(state.get("intake_recorded", self.base_watermark))

    def put(self, config, checkpoint, metadata, new_versions):
        params = self.params(config)
        watermark = self.projected_watermark(checkpoint)
        fmt, payload = self.serde.dumps_typed((checkpoint, metadata))
        with self.store.fenced(self.lease) as db:
            head = db.execute(text("""
                SELECT checkpoint_id, watermark, fence FROM graph_checkpoints
                WHERE run_id = :run AND namespace = :namespace
                ORDER BY fence DESC, checkpoint_id DESC LIMIT 1
            """), params).one_or_none()
            if (watermark != self.store.watermark(db, self.lease)
                    or (head and watermark < head.watermark)
                    or (head and head.fence == self.lease.fence and checkpoint["id"] <= head.checkpoint_id)):
                raise InvalidProjection
            db.execute(text("""
                INSERT INTO graph_checkpoints
                    (run_id, namespace, checkpoint_id, parent_id, fence, schema_version, watermark, format, payload)
                VALUES (:run, :namespace, :new_id, :checkpoint_id, :fence, :schema, :watermark, :format, :payload)
            """), {**params, "new_id": checkpoint["id"], "schema": SCHEMA_VERSION,
                   "watermark": watermark, "format": fmt, "payload": payload})
        return self.config(checkpoint["id"])

    def put_writes(self, config, writes, task_id, task_path=""):
        params = self.params(config)
        with self.store.fenced(self.lease) as db:
            if not params["checkpoint_id"]:
                raise InvalidProjection
            for index, (channel, value) in enumerate(writes):
                fmt, payload = self.serde.dumps_typed(value)
                db.execute(text("""
                    INSERT INTO graph_pending_writes
                        (run_id, namespace, checkpoint_id, fence, task_id, task_path,
                         write_index, channel, format, payload)
                    VALUES (:run, :namespace, :checkpoint_id, :fence, :task, :path,
                            :index, :channel, :format, :payload)
                    ON CONFLICT (run_id, namespace, checkpoint_id, fence, task_id, write_index)
                    DO UPDATE SET payload = EXCLUDED.payload, format = EXCLUDED.format
                    WHERE EXCLUDED.write_index < 0
                """), {**params, "task": task_id, "path": task_path,
                       "index": WRITES_IDX_MAP.get(channel, index), "channel": channel,
                       "format": fmt, "payload": payload})
