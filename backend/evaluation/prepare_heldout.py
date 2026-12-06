"""Build the restricted EVAL-120 package offline from its verified source archives."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile

from evaluation.heldout import CANDIDATE, DATABASE, MODELS, ORIGINAL, REVIEW, digest, runtime_fixture


ADJUDICATION = "f496ba4287c4abad3b7ecc949405c12b4ca83cb32df87833c181a36871aff589"
BASE = "c2fde6ba7bfd37504a0bdf8e07e179d3567e2768"


def write(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())


def stage(source):
    fixtures = json.loads(source.read("fixtures.json"))
    checkpoints = json.loads(source.read("case-checkpoints.json"))
    runtime = {}
    clocks = Counter()
    for case, fixture in fixtures.items():
        contract = checkpoints[case]
        selected = runtime_fixture(fixture)
        selected["queue_grants"] = contract["staffing"]["required_grants"]
        selected["trusted_triage_evidence"] = {
            key: value for key, value in fixture.get("trusted_triage_evidence", {}).items()
            if key in ("verified_by", "verified_impact", "verified_urgency",
                       "category", "effective_priority", "observation")
        }
        if not selected["trusted_triage_evidence"]:
            del selected["trusted_triage_evidence"]
        if fault := selected.get("provider_fault"):
            selected["provider_fault"] = {key: value for key, value in fault.items()
                                          if key in ("operation", "outcome", "stage")}
        if fixture["fixture_clock"] != "database_deadline":
            raise ValueError("Unsupported fixture clock")
        snapshots = {(row["source_id"], row["version"]): row for row in fixture["publication_snapshot"]}
        highest = {}
        for doc in fixture["documents"]:
            key = doc["source_id"]
            highest[key] = max(highest.get(key, 0), doc["version"])
        references = {(doc["source_id"], doc["version"]) for doc in fixture["documents"]}
        if references != snapshots.keys() or len(snapshots) != len(fixture["publication_snapshot"]):
            raise ValueError("Publication inventory differs from fixture documents")
        for (name, version), row in snapshots.items():
            if (row["superseded_at"] is None) != (version == highest[name]):
                raise ValueError("Publication snapshot is incompatible with version-ordered ingestion")
            if row["superseded_at"]:
                successor = snapshots[(name, highest[name])]
                if row["published_at"] >= row["superseded_at"] or row["superseded_at"] != successor["published_at"]:
                    raise ValueError("Unexpected publication order")
        contract["publication_snapshot"] = fixture["publication_snapshot"]
        contract["event_expectations"] = {str(i): event["expect"] for i, event in enumerate(fixture["events"])
                                          if "expect" in event}
        for event in fixture["events"]:
            if event["type"] == "timeout":
                kind = "optional_matching_wait" if event.get("if_open") else "required_matching_wait"
                if event["clock_contract"] != kind:
                    raise ValueError("Unexpected expiry semantics")
                clocks[kind] += 1
        runtime[case] = selected
    if clocks != {"optional_matching_wait": 62, "required_matching_wait": 7}:
        raise ValueError("Unexpected expiry populations")
    runtime["E120-064"]["transfer"] = {"actor": "engineer", "queue": "collaboration", "assignee": "engineer"}
    for case in ("E120-022", "E120-064"):
        checkpoints[case]["owner_handoff"] = (
            "Staffed Manual Triage retains P1 ownership, incident coordination and escalation."
            if case == "E120-022" else "Scoped engineer executes and receives separate P2 Collaboration transfer."
        )
    return runtime, checkpoints


def build(candidate, adjudication, output):
    if digest(candidate) != CANDIDATE or digest(adjudication) != ADJUDICATION:
        raise ValueError("Unexpected source archive")
    repo = Path(__file__).resolve().parents[2]

    def git(*args):
        return subprocess.check_output(("git", "-C", str(repo), *args))

    revision = git("rev-parse", "HEAD").decode().strip()
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Build from a committed checkout")
    subprocess.run(("git", "-C", str(repo), "merge-base", "--is-ancestor", BASE, revision), check=True)
    with ZipFile(candidate) as source, ZipFile(adjudication) as original:
        readiness = json.loads(source.read("manifest.readiness.json"))
        hashes = readiness["member_sha256"]
        if len(hashes) != 25 or set(hashes) | {"manifest.readiness.json"} != set(source.namelist()):
            raise ValueError("Incomplete candidate member inventory")
        if any(sha256(source.read(name)).hexdigest() != value for name, value in hashes.items()):
            raise ValueError("Corrupted candidate member")
        for path, expected in ORIGINAL.items():
            name = Path(path).name
            original_name, = [item for item in original.namelist() if Path(item).name == name]
            if source.read(name) != original.read(original_name) or hashes[name] != expected:
                raise ValueError("Original cases or gates changed")
        runtime, checkpoints = stage(source)
        output.mkdir()
        (output / "runtime").mkdir()
        (output / "scoring").mkdir()
        for filename in ORIGINAL:
            (output / filename).write_bytes(source.read(Path(filename).name))
        for name in ("scoring-cohorts", "claim-evidence", "section-mapping"):
            (output / "scoring" / f"{name}.json").write_bytes(source.read(f"{name}.json"))
        (output / "scoring/answer-key.json").write_bytes(source.read("candidate-answer-key.json"))
        write(output / "runtime/fixtures.json", runtime)
        write(output / "scoring/checkpoints.json", checkpoints)
    tracked = git("ls-files", "-z", "backend").decode().strip("\0").split("\0")
    write(output / "configuration.json", {
        "application_revision": revision,
        "backend_sha256": {name.removeprefix("backend/"): digest(repo / name) for name in tracked
                           if name.endswith((".py", ".ini", ".txt", "Dockerfile")) and "/tests/" not in name},
        "mode": "live", "models": MODELS, "python": "3.13.7", "google_genai": "2.34.0",
        "provider": {"prompt": "triage-v3", "embedding_format": "asymmetric-search-v1",
                     "faults": "Gemini SDK loopback", "seed": None, "provider_internal_revision": None},
        "runner_image": "sha256:18bc01972b8a5805d0c4bb1141d97b87009a66693f03da0978055bcd3b2a66cb",
        "database": {"settings": DATABASE, "migration": "0009_investigation_handoff",
                     "image": "sha256:feb68f4f15446397d8cac7f4fe48fe4586de83160d1fc48b46283312d1a33966",
                     "server_version": "17.10", "vector_version": "0.8.2",
                     "storage": "tmpfs", "published_ports": [], "isolation": "fresh database per case"},
        "retrieval": {"mode": "hybrid", "gate_depth": 5, "rank_unit": "indexed chunk",
                      "stage": "first observed hybrid lookup at labeled answer stage"},
        "latency": {"percentile": "nearest-rank p95", "boundary": "in-process TestClient and worker",
                    "includes_ingress": False},
    })
    write(output / "provenance.json", {
        "original_adjudication_sha256": ADJUDICATION, "readiness_archive_sha256": CANDIDATE,
        "readiness_members_sha256": hashes, "verification_base": BASE,
        "review": REVIEW, "approval_scope": "Owner approved methodology and finalization in principle. "
        "Ratification of the generated manifest digest and separate execution authorization are outstanding.",
        "limitations": ["Repeated fictional families and scripted replies limit independent generalization.",
                        "Eight empty corpora do not establish populated exclusion coverage.",
                        "Staffing is based on synthetic active identities and live grants."],
    })
    write(output / "manifest.json", {
        "schema": 1, "partition": "held-out", "status": "prepared-for-freeze",
        "source_candidate_sha256": CANDIDATE, "review": REVIEW, "human_review_records": [],
        "files_sha256": {path.relative_to(output).as_posix(): digest(path)
                         for path in output.rglob("*") if path.is_file()},
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("adjudication", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.candidate, args.adjudication, args.output)
