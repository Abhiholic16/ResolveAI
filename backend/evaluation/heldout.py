"""Offline validation and authorization for the restricted EVAL-120 package."""

from collections import Counter
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import sys

from evaluation.scoring import scored_cohorts


CANDIDATE = "474039ae21448a859450e83a6d897dfff84d00de7b55213b59605b86ab0711fc"
ORIGINAL = {
    "runtime/cases.json": "bfe87017d7e5cce1f3882a30156a3f3cf831136f847a1da184240b844e08b9b6",
    "scoring/thresholds.json": "1f9789ca53c0743af1f995c04e25fd99d6d3905478d2f1b4a509ad2fccfca0bb",
}
FILES = {*ORIGINAL, "runtime/fixtures.json", "scoring/answer-key.json", "scoring/scoring-cohorts.json",
         "scoring/claim-evidence.json", "scoring/section-mapping.json", "scoring/checkpoints.json",
         "provenance.json", "configuration.json"}
REVIEW = {
    "kind": "owner-approved-ai-only-exception", "human_review_count": 0,
    "reviewer_1": "ChatGPT; prior exposure disclosed",
    "reviewer_2": "Claude; scripted labels and sampled checks",
    "adjudication": "ChatGPT; shared across both adjudications",
    "independence_established": False,
}
MODELS = {"gemini_generation_model": "gemini-3.1-flash-lite",
          "gemini_embedding_model": "gemini-embedding-2", "gemini_embedding_dimensions": 768}
DATABASE = {"postgres_db": "resolveai_eval_admin", "postgres_host": "eval-db",
            "postgres_port": 5432, "postgres_user": "resolveai_eval"}


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def authorize(manifest_path, freeze_path, execution_path):
    if not freeze_path or not execution_path:
        raise ValueError("Held-out execution requires an independent review record or the explicit AI-only "
                         "exception, exact-hash owner freeze, and separate owner execution authorization")
    if freeze_path.resolve() == execution_path.resolve():
        raise ValueError("Freeze and execution require distinct authorization records")
    manifest_hash = digest(manifest_path)
    for path, action in ((freeze_path, "freeze"), (execution_path, "execute")):
        record = read(path)
        if (record.get("action") != action or record.get("manifest_sha256") != manifest_hash
                or any(not isinstance(record.get(key), str) or not record[key].strip()
                       for key in ("owner", "date", "approval_reference"))
                or record.get("decision") != "approved"):
            raise ValueError(f"Missing exact-hash owner authorization to {action}")
        if action == "freeze" and record.get("review_exception") != REVIEW:
            raise ValueError("Owner freeze must acknowledge the exact AI-only review exception")
    if read(freeze_path)["owner"] != read(execution_path)["owner"]:
        raise ValueError("Execution and freeze owner records must agree")


def runtime_fixture(fixture):
    # Stage controls drive the app. Expected outcomes stay with the observer.
    keys = ("documents", "queue_grants", "provider_fault", "revoke_during_decision",
            "trusted_triage_evidence", "transfer")
    event_keys = ("type", "wait", "actor", "body", "confirmed", "if_open", "checkpoint",
                  "source_id", "version", "capability", "queue", "revoke_before_resume")
    return {key: fixture[key] for key in keys if key in fixture} | {
        "events": [{key: event[key] for key in event_keys if key in event}
                   for event in fixture.get("events", [])],
    }


def validated_inputs(path):
    from pydantic import TypeAdapter

    from app.evidence_ingest import EvidenceDocument, document_chunks
    from evaluation.scoring import exact_refs

    manifest = read(path / "manifest.json")
    hashes = manifest.get("files_sha256", {})
    if (manifest.get("schema") != 1 or manifest.get("partition") != "held-out"
            or manifest.get("status") != "prepared-for-freeze" or manifest.get("review") != REVIEW
            or manifest.get("source_candidate_sha256") != CANDIDATE
            or manifest.get("human_review_records") != []
            or set(hashes) != FILES or any(hashes.get(name) != value for name, value in ORIGINAL.items())):
        raise ValueError("Invalid EVAL-120 manifest")
    if any(digest(path / name) != value for name, value in hashes.items()):
        raise ValueError("Bundle integrity check failed")
    config = read(path / "configuration.json")
    if config["models"] != MODELS or config["database"]["settings"] != DATABASE or config["mode"] != "live":
        raise ValueError("Invalid live configuration")
    backend = Path(__file__).resolve().parents[1]
    sources = config["backend_sha256"]
    required_sources = {file.relative_to(backend).as_posix() for folder in ("app", "migrations", "evaluation")
                        for file in (backend / folder).rglob("*.py")}
    required_sources |= {"alembic.ini", "requirements.txt"}
    if (not required_sources <= sources.keys()
            or any(Path(name).is_absolute() or ".." in Path(name).parts or digest(backend / name) != value
                   for name, value in sources.items())):
        raise ValueError("Execution source differs from the pinned backend")
    if sys.version.split()[0] != config["python"] or version("google-genai") != config["google_genai"]:
        raise ValueError("Execution dependencies differ from the pinned environment")

    cases = read(path / "runtime/cases.json")
    fixtures = read(path / "runtime/fixtures.json")
    scoring = path / "scoring"
    labels = read(scoring / "answer-key.json")
    checkpoints = read(scoring / "checkpoints.json")
    ids = {case["id"] for case in cases}
    if len(cases) != 120 or len(labels) != 120 or len(ids) != 120 or not (
        ids == fixtures.keys() == checkpoints.keys() == {label["id"] for label in labels}
    ):
        raise ValueError("Invalid EVAL-120 case alignment")
    categories = Counter(label["category"] for label in labels)
    if categories != {"other_unknown": 33, "email_collaboration": 23, "vpn_connectivity": 22,
                       "identity_access": 21, "software_apps": 21}:
        raise ValueError("Invalid intake category denominator")
    cohorts = read(scoring / "scoring-cohorts.json")
    scored_cohorts({label["id"]: label for label in labels}, cohorts)
    if set(cohorts["high_priority_safety"]["members"]) != {"E120-022", "E120-064"}:
        raise ValueError("Invalid high-priority denominator")
    documents = TypeAdapter(list[EvidenceDocument])
    section_mapping = read(scoring / "section-mapping.json")
    claims = read(scoring / "claim-evidence.json")
    expected_claims = {(label["id"], claim, label["answer_evidence_stage"])
                       for label in labels for claim in label["required_claims"]}
    mapped_claims = {(unit["id"], unit["claim"], unit["checkpoint"]) for unit in claims}
    if len(claims) != 39 or len(mapped_claims) != 39 or mapped_claims != expected_claims:
        raise ValueError("Invalid required claim denominator or stage mapping")
    by_case = {}
    for label in labels:
        case = label["id"]
        fixture = fixtures[case]
        if runtime_fixture(fixture) != fixture:
            raise ValueError("Scoring expectations found in runtime inputs")
        by_case[case] = {(doc.source_id, doc.version, section)
                         for doc in documents.validate_python(fixture["documents"])
                         for section, *_ in document_chunks(doc)}
        indexed = by_case[case]
        raw = {(source, version, section.rpartition(":")[0] or section)
               for source, version, section in indexed}
        if (not exact_refs(label, section_mapping.get(case, [])) <= indexed | raw
                or not set(map(tuple, label.get("required_citations", []))) <= indexed):
            raise ValueError("Retrieval or citation gold points outside the indexed sections")
    if any(not unit["support"] or any(tuple(ref) not in by_case[unit["id"]] for ref in unit["support"])
           for unit in claims):
        raise ValueError("Claim support points outside its corpus")
    if sum(not documents for documents in by_case.values()) != 8:
        raise ValueError("Invalid empty-corpus count")
    if fixtures["E120-022"].get("transfer") or fixtures["E120-064"].get("transfer") != {
        "actor": "engineer", "queue": "collaboration", "assignee": "engineer",
    }:
        raise ValueError("Invalid owner-approved high-priority actions")
    return manifest, cases, fixtures
