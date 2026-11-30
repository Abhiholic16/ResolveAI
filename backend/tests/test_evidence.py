"""Real PostgreSQL regressions for evidence scope, indexing and revocation."""

from uuid import uuid4
from sqlalchemy import text

from app.database import make_engine
from app.evidence import Citation, EvidenceScope, read_citation, search
from app.evidence_ingest import EvidenceDocument, backfill, ingest
from app.seed_demo import SLUG, fixture_id
from test_auth import store  # noqa: F401 - shared isolated database fixture

MODEL = "gemini-embedding-2"


class RecordingProvider:
    def __init__(self):
        self.inputs = []

    def embed(self, data, deadline, *, title):
        self.inputs.append((title, data.value))
        return [1.0] + [0.0] * 767


def test_evidence_eligibility_and_versioned_embeddings(store):
    settings, _ = store
    engine = make_engine(settings)
    employee = EvidenceScope(fixture_id(SLUG), fixture_id("employee"), "employee")
    staff = EvidenceScope(fixture_id(SLUG), fixture_id("engineer"), "staff")
    documents = [EvidenceDocument.model_validate({
        "source_id": "willow-sign-in-guide", "version": 1, "title": "Willow Sign-In WS-228",
        "category": "identity_access", "kind": "kb", "policy": "self_help",
        "provenance": "reviewed-fictional", "sections": [{
            "id": "procedure", "heading": "Approved next steps",
            "paragraphs": ["Willow Sign-In displays WS-228 after a prompt expires."],
        }],
    }), EvidenceDocument.model_validate({
        "source_id": "willow-sign-in-case", "version": 1, "title": "Willow Sign-In WS-228",
        "category": "identity_access", "kind": "historical", "policy": "staff_reference",
        "provenance": "reviewed-fictional", "queue": "identity",
        "problem": "Willow Sign-In displays WS-228 after a prompt expires.",
        "outcome": {
            "root_cause": "Opened an old request.", "resolution": "Created a fresh request.",
            "observed_outcome": "Opened the workspace.",
        },
    })]
    try:
        with engine.begin() as connection:
            assert ingest(connection, SLUG, documents) == len(documents)
            assert ingest(connection, SLUG, documents) == 0
            employee_rows = search(connection, employee, "WS-228", mode="lexical")
            assert employee_rows and {row.source_id for row in employee_rows} == {"willow-sign-in-guide"}
            assert search(connection, employee, "Willow irrelevant", mode="lexical")
            foreign = EvidenceScope(uuid4(), employee.user_id, "employee")
            assert search(connection, foreign, "WS-228", mode="lexical") == []
            staff_rows = search(connection, staff, "WS-228", mode="lexical")
            row, = staff_rows
            assert row.kind == "historical" and row.payload["observed_outcome"]
            citation = Citation(row.source_id, row.version, row.id)
            assert read_citation(connection, staff, citation)
            assert read_citation(connection, employee, citation) is None
            assert read_citation(connection, staff, Citation(row.source_id, 2, row.id)) is None

        provider = RecordingProvider()
        assert backfill(engine, SLUG, provider, MODEL, 100) > 0
        assert backfill(engine, SLUG, provider, MODEL, 100) == 0
        historical = next(item for item in documents if item.source_id == row.source_id)
        assert (historical.title, historical.problem) in provider.inputs
        assert all(historical.outcome.root_cause not in body for _, body in provider.inputs)
        with engine.begin() as connection:
            assert search(connection, employee, "WS-228", mode="vector", embedding=[1.0] + [0.0] * 767)
            assert search(connection, employee, "WS-228", embedding=[1.0] + [0.0] * 767)[0].source_id == "willow-sign-in-guide"
            current = next(item for item in documents if item.source_id == "willow-sign-in-guide")
            old = employee_rows[0]
            old_citation = Citation(old.source_id, old.version, old.id)
            assert ingest(connection, SLUG, [current.model_copy(update={"version": 2})]) == 1
            assert read_citation(connection, employee, old_citation) is None
            connection.execute(text("""
                UPDATE evidence_documents SET revoked_at=now()
                WHERE source_id='willow-sign-in-guide' AND version=2
            """))
            assert ingest(connection, SLUG, [current.model_copy(update={"version": 2})]) == 0
            assert search(connection, employee, "WS-228", mode="lexical") == []
            assert search(connection, employee, "WS-228", mode="vector", embedding=[1.0] + [0.0] * 767) == []
            connection.execute(text("""
                UPDATE grants SET revoked_at=now()
                WHERE user_id=:user_id AND capability='queue.read'
            """), {"user_id": staff.user_id})
            assert read_citation(connection, staff, citation) is None
            assert search(connection, staff, "WS-228", mode="lexical") == []
    finally:
        engine.dispose()
