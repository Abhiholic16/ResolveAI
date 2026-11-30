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


## Trace a Phase 3 investigation through the source

1. `backend/app/evidence_ingest.py` builds section-level knowledge chunks and one logical record per historical ticket. The historical embedding represents the title and problem. The reviewed cause, resolution and outcome stay in its payload. This lets a match support comparison with a past incident without assuming the same cause for the new one.
2. `backend/app/ai_provider.py` requests 768 dimensions, validates the returned shape and normalizes the vector. In `backend/app/evidence.py`, pgvector's cosine distance orders semantic matches. Keyword search combines PostgreSQL full-text ranking with exact identifiers. The hybrid query takes 20 candidates per method and sums `1 / (60 + rank)` when a record appears in a list. It returns five records and can make one wider lexical pass when the result comes back short.
3. The provider uses a versioned prompt and a Pydantic schema for category, action, evidence IDs, missing facts, rationale and an optional confidence estimate. `backend/app/worker_investigation.py` permits employee guidance only when a reviewed procedure, the selected citation and the model output agree. The confidence estimate is descriptive and never authorizes resolution.
4. `backend/app/worker.py` dispatches LangGraph nodes using the current job and wait kind. `backend/app/worker_store.py` and `backend/app/worker_checkpoint.py` fence old leases. The committed step ledger records durable progress. `backend/app/human_waits.py` gives a clarification one terminal event even when an engineer suggestion, employee reply and deadline compete.
5. `backend/app/ticket_api.py` projects handoff and evidence through ticket and audience scopes. Employees can confirm a result while a citation is current. Engineers receive the actions, observations and gaps for manual continuation. Evidence from older cases records those cases' outcomes.
6. `backend/app/retrieval_smoke.py` compares rank metrics on the same development queries. Hit Rate measures whether a gold source appeared, Recall measures how many eligible gold sources appeared, and reciprocal rank gives more credit to earlier results. A production decision needs separate checks for source authorization, citation validity, claim grounding, correct abstention, resolution and latency. See [evaluation design](EVALUATION.md).

## Knowledge-owned applicability and held-out review

For FR-06/07, WF-01/02 and AC-01/02/06 follow the section schema in [applicability.py](../backend/app/applicability.py), the additive importer and the fenced worker. An approved KB section declares alternate service phrases and one or more required fact groups. Within a fact group the alternatives are equivalent, while all groups must be present. Facts include symptom, exact error, environment, device, account and prerequisite. Exclusions, uncertainty, concurrent approvals and governed risk can prevent self-help. A new approved article can add a service and procedure with a new version through the importer. The deterministic phrase matcher covers reviewed language patterns and still requires clarification for unsupported paraphrases.

**How does this differ from ranking?** Cosine similarity and full-text ranking retrieve related sections. An applicability match checks whether the facts reported for the current issue meet the approved procedure's conditions. The worker only forwards approved public facts and one authorized procedure to Gemini. Structured output can corroborate or abstain. It cannot change access, risk, confirmation requirements or the ticket state.

**What would you use the previous resolution for?** A historical match helps the assigned engineer investigate. The problem and title retrieve the prior case as one logical record. Its resolution remains staff-scoped and describes a previous observable outcome.

**What happens when evidence changes?** The worker checks live applicability and citation at decision and commit boundaries. Publication and confirmation repeat the check. Internal continuation text remains scoped to the engineer and its current grant. Positive employee confirmation is a separate observed event.

**How do fixtures and gold labels differ?** Fixtures set up the documents, access and event schedule. Gold labels define which observed outcomes and claims count. Two humans review the same fixtures independently before seeing provisional labels or outputs. Document disagreements, approve the scoring denominator and hash the frozen bundle. Learning from a held-out failure turns the affected fixture into development evidence and requires evaluation on a new untouched exercise.

**What do retrieval metrics tell you?** Hit Rate@5 counts cases with any eligible gold in the first five chunks. Recall@5 counts the eligible gold references found, averaged per case. MRR averages the inverse rank of the first hit, with zero for a miss. Each measures retrieval under a specific audience and snapshot. Independently assess citation validity, procedure applicability, grounding, safety and workflow outcomes.

An applicability record can pin supporting sections. Follow the immutable references across decision, publication and confirmation. In the Mica Render development family, the procedure directs the requester to open a built-in sample preview and cites a separate read-only safety reference. Removing either dependency invalidates automated guidance.
