# ResolveAI technical learning guide

## Phase 3 evidence checkpoint

Read [the migration](../backend/migrations/versions/0007_evidence.py), then follow [the importer](../backend/app/evidence_ingest.py) to [the search and citation queries](../backend/app/evidence.py). Start with the isolated commands in the [README](../README.md#phase-3-evidence-checkpoint) and compare the first import with an immediate replay. The second import finds the same version and content hash and records zero new versions. A changed document needs a new version. Once the current version is revoked, the older one stays ineligible.

Compare the body and payload of one historical row. Only the problem and title enter lexical and vector matching. A similar incident's root cause becomes useful as a hypothesis after staff check its applicability. The staff payload retains the prior resolution and what actually happened.

The [evidence regression](../backend/tests/test_evidence.py) runs on real PostgreSQL when `RUN_POSTGRES_AUTH_TESTS=1`. It checks a forged citation version, changes the current version, revokes the document and removes the staff grant. Watch the same citation ID disappear from the projection. A vector can still exist in storage after authorization changes, so the ranking query must join back to live eligibility.

The [Gemini adapter](../backend/app/ai_provider.py) separates the two model IDs and bounds each attempt. Reproduce the opt-in smoke using the [evaluation commands](EVALUATION.md#phase-31-provider-checkpoint). Compare the adapter's timing and token fields with the database search timing. Each measures a different part of the path.

## Phase 3 direct citation and corpus checkpoint

An exact citation is the combination of source ID, version and chunk UUID. A UUID alone cannot resolve a citation. Loading a citation through a ticket also checks the actor, the current ticket scope, and the evidence policy in the same database snapshot. Keeping a vector for a retired version is compatible with immediate revocation at read time.

The corpus tests exercise local token counts with long paragraphs. Historical cases bypass KB chunking. That preserves the rank and payload of a historical case as one unit when a symptom recurs with a different cause.

## Phase 3 investigation checkpoint

A provider reservation and a committed decision describe distinct recovery states. The reservation prevents an expired worker from triggering a second logical call. The step ledger tells the successor which state it can publish after checking the current fence and citation. A provider response can suggest a procedure, while only a matching employee confirmation and a current eligible citation can resolve the ticket.

A browser confirmation uses the same wait identity and idempotent message command as clarification. Ordinary conversation never advances the wait. An engineer receives the route and reason when automation abstains, with historical analogues read under current queue grants.
