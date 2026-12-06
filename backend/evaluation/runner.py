"""Run one explicitly permitted synthetic partition against isolated databases."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import logging
from pathlib import Path
import os
import secrets
from uuid import uuid4
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from pydantic import TypeAdapter
from sqlalchemy import text
from starlette.testclient import TestClient

from app.ai_provider import Decision, GeminiProvider
from app.database import make_engine
from app.evidence_ingest import EvidenceDocument, backfill, ingest
from app.main import create_app
from app.seed_demo import SLUG, fixture_id, seed
from app.settings import Settings
from evaluation.exercise import ORIGIN, exercise
from evaluation.heldout import authorize, runtime_fixture, validated_inputs
from evaluation.provider_faults import fault_adapter
from evaluation.scoring import score, staged_failures


SCORING_FILES = ("scoring-cohorts.json", "claim-evidence.json", "section-mapping.json")

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_bundle(path, allow_frozen, freeze=None, execution=None):
    if (path / "manifest.readiness.json").exists():
        raise ValueError("A readiness candidate cannot be executed")
    manifest = read(path / "manifest.json")
    if manifest["partition"] == "held-out":
        if not allow_frozen:
            raise ValueError("Held-out execution requires explicit opt-in")
        authorize(path / "manifest.json", freeze, execution)
        return validated_inputs(path)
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
            "PHASE3_INVESTIGATION_ENABLED": "true", "DEMO_CLARIFICATION_ENABLED": "false",
        }):
            command.upgrade(Config("alembic.ini"), "head")
            seed()
            yield Settings(), password
    finally:
        with admin.connect() as db:
            db.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def run_case(settings, case, fixture, mode):
    fixture = runtime_fixture(fixture)
    documents = TypeAdapter(list[EvidenceDocument]).validate_python(fixture["documents"])
    with database(settings) as (isolated, password):
        with TestClient(create_app(isolated), base_url=ORIGIN) as employee:
            engine = employee.app.state.engine
            with engine.begin() as db:
                ingest(db, SLUG, documents)
                for grant in fixture.get("queue_grants", []):
                    for capability in grant.get("capabilities", ("queue.read", "queue.assign")):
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
                fault = fixture.get("provider_fault")
                with fault_adapter(isolated, fault) as transport:
                    return exercise(employee, password, engine, provider, log, case, fixture, isolated, transport)
            finally:
                logger.removeHandler(log)
                logger.setLevel(level)
                if mode == "live":
                    provider.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--mode", choices=["deterministic", "mocked", "live"], default="deterministic")
    parser.add_argument("--allow-frozen", action="store_true")
    parser.add_argument("--freeze-record", type=Path)
    parser.add_argument("--execution-record", type=Path)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.preflight:
        manifest, cases, _ = validated_inputs(args.bundle)
        print(f"Verified {len(cases)} restricted inputs offline ({manifest['status']})")
        return
    if args.output is None:
        parser.error("--output is required for evaluation")
    manifest, cases, fixtures = load_bundle(args.bundle, args.allow_frozen,
                                            args.freeze_record, args.execution_record)
    heldout = manifest["partition"] == "held-out"
    scoring = args.bundle / "scoring" if heldout else args.bundle
    runtime_contracts = read(scoring / "checkpoints.json") if heldout else None
    settings = Settings()
    if settings.postgres_db != "resolveai_eval_admin":
        parser.error("Use a disposable database server and set POSTGRES_DB=resolveai_eval_admin")
    if heldout:
        config = read(args.bundle / "configuration.json")
        pinned = config["models"] | config["database"]["settings"]
        if (args.mode != "live" or not settings.gemini_api_key
                or any(getattr(settings, key) != value for key, value in pinned.items())):
            parser.error("Held-out execution requires the pinned live models and isolated database settings")
    labels = thresholds = None
    if (scoring / "answer-key.json").exists():
        labels = read(scoring / "answer-key.json")
        if {label["id"] for label in labels} != {case["id"] for case in cases} or len(labels) != len(cases):
            raise ValueError("Exactly one scoring label is required per case")
        thresholds = read(scoring / "thresholds.json")
        if manifest["partition"] == "held-out":
            proposed = read(Path(__file__).with_name("thresholds.json"))
            for name, rule in proposed.items():
                direction, minimum = next(iter(rule.items()))
                candidate = thresholds.get(name, {}).get(direction)
                if candidate is None or (candidate < minimum if direction == "min" else candidate > minimum):
                    raise ValueError(f"The frozen scoring configuration weakens {name}")
    results = []
    for case in cases:
        try:
            results.append(run_case(settings, case, fixtures[case["id"]], args.mode))
        except Exception as error:
            results.append({"id": case["id"], "failed_request": type(error).__name__,
                            "failed_invariant": str(error) if type(error) is ValueError else None})
    contract_failures = staged_failures(results, fixtures, runtime_contracts)
    result = {"partition": manifest["partition"], "mode": args.mode, "results": results,
              "contract_failures": contract_failures,
              "configuration": {
                  "generation_model": settings.gemini_generation_model,
                  "embedding_model": settings.gemini_embedding_model,
                  "embedding_dimensions": settings.gemini_embedding_dimensions,
                  "healthy_provider": "gemini" if args.mode == "live" else "deterministic",
                  "fault_provider": "gemini-sdk-loopback",
              }}
    if labels is not None:
        scoring_inputs = [read(scoring / name) if (scoring / name).exists() else None
                          for name in SCORING_FILES]
        result["score"] = score(results, labels, thresholds, *scoring_inputs)
        result["score"]["incomplete"].extend(contract_failures)
        if contract_failures:
            result["score"]["passed"] = False
        report = ["# ResolveAI evaluation report", "", f"Partition: {manifest['partition']}. Mode: {args.mode}.",
                  "", "| Metric | Sample size | Observed | Gate |", "| --- | ---: | ---: | --- |"]
        for name, metric in result["score"]["metrics"].items():
            report.append(f"| {name} | {metric['n']} | {metric['value']} | {metric.get('passed', 'report only')} |")
        report.extend(["", f"Overall gate passed: {result['score']['passed']}.",
                       f"Incomplete evidence: {len(result['score']['incomplete'])}."])
        args.output.with_suffix(".md").write_text("\n".join(report) + "\n", encoding="utf-8")
    args.output.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    if (contract_failures or any("failed_request" in row for row in results)
            or result.get("score", {}).get("incomplete")
            or result.get("score", {}).get("passed") is False):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
