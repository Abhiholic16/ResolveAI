# ResolveAI roadmap

_Phase 1 package v1.3 · Design for owner review._

Design and verification milestones. Dates and staffing remain open. Phase 1 signoff is a separate decision from implementation or MVP release.

| Milestone | Dependencies and proposed exit evidence |
| --- | --- |
| 1. Design signoff | Product and engineering review the ten documents, three scenarios, policy, interfaces, traceability, source gaps and provisional defaults. Record signoff and open decision owners before Phase 2. |
| 2. Engineering foundation | Establish Compose and CI, signed-in role views, database migrations, synthetic seed, intake, manual queues, lifecycle, domain audit and persistent worker. Pass FND-01–07 below with recorded evidence. Covers FR-01–03, FR-09, FR-12–13 and relevant NFRs. |
| 3. Knowledge and diagnosis | **Completed 13 December 2026.** Establish ingest/index/publication and revocation, triage and override policy, tool adapters and single bounded graph. Deliver VPN and unknown-app scenarios. Verify AC-01, AC-02, AC-05, AC-06. |
| 4. Governed simulation | Add AI draft, engineer review, independent approval, atomic receipt, verification and hold. Prove post-commit crash replay, rollback and authorization races. Verify AC-03 and AC-04 including the supplemental governed regression cases in Evaluation. |
| 5. MVP evidence | Complete actual-record analytics, keyboard and routing checks, restart drills, verified provider config, held-out and load reports. Resolve release blockers and pass all AC families. Keep Langfuse as a later choice. |

## Requirement traceability

| Requirements | Design ownership | Acceptance |
| --- | --- | --- |
| WF-01, FR-01–02 | [API](API.md), [Workflows](WORKFLOWS.md), [Database](DATABASE.md) | AC-01a/b, AC-05b, AC-07b |
| WF-02, FR-03–05 | [Workflows](WORKFLOWS.md), [API](API.md), [PRD triage policy](PRD.md#deterministic-triage-and-routing) | AC-02, AC-04b, AC-05a/b |
| FR-06–07 | [Architecture](ARCHITECTURE.md), [Security](SECURITY.md) | AC-01a/b, AC-02, AC-05a, AC-06a/b |
| WF-03, FR-08–11 | [Workflows](WORKFLOWS.md), [Database](DATABASE.md), [API](API.md), [Security](SECURITY.md) | AC-03a/b, AC-04a/b, AC-05b, AC-06b |
| FR-12–14 | [Database](DATABASE.md), [Architecture](ARCHITECTURE.md), [Datasets](DATASETS.md) | AC-04b, AC-07a/c |
| NFR-01–03 | [Security](SECURITY.md), [Datasets](DATASETS.md) | AC-04a/b, AC-06a/b, AC-07a |
| NFR-04–05 | [Workflows](WORKFLOWS.md), [Database](DATABASE.md) | AC-03a/b, AC-05a/b, AC-07a/c |
| NFR-06–07 | [Architecture](ARCHITECTURE.md), [Evaluation](EVALUATION.md) | AC-07b/c |

PRD §9 retains the more granular requirement mapping for each fixture. Trace v1.3 intake and bindings through PRD §5, API and Database to FND-02/03 and AC-05. Trace wait identity and deadlines through PRD §6, API, Workflows and Database to the wait race suite and AC-01/03/04. Trace fenced recovery through Database and Workflows to FND-05 and AC-03b. Trace scoped simulator execution and linked holds through PRD §7, Security and Database to the AC-03b/04a supplements. EVAL-120 and DEMO-LOAD are evidence obligations for release. No feature is considered complete from document review alone.

## Open decisions

| Decision | Proposed treatment and owner |
| --- | --- |
| Unavailable pasted notes and standalone brief | Product reconciles recovered material or explicitly accepts the source limitation at Phase 1 signoff. The recovered v1.1 attachment and accessible review are the design inputs. |
| Fictional policy and operational defaults | Product and Support ratify matrix, grants, queue ownership, waits, retries and execution caps at design signoff. |
| Model, embedding, quotas, latency, cost and data terms | Engineering validates actual Gemini project behavior before provider-backed evaluation and freezes configuration. |
| Exact authentication settings, retention, backup schedule and reconciler assignment | Engineering and Support confirm at design review and freeze before hosted demo. |
| Checkpointer fence integration | Backend/worker owner pins and spikes transaction-owned saver and pending writes by FND-05. Deployment capacity remains a benchmark question for MVP. |
| Thresholds and frozen slice counts | Product and evaluation owner approve before freeze. Hit Rate@5 retains v1.1 threshold. Recall@5, MRR and citation validity start report-only. |
| Supplementary dataset selection | Evaluation owner selects and reviews only if needed. It is optional and separate from release gates. |

Product signoff pending, including source reconciliation or explicit baseline acceptance. Engineering signoff pending, including design feasibility and Phase 2 ownership. Assign named owners before engineering authorization. The Phase 2 authorization and MVP release decisions remain pending.

## Phase 2 foundation exit

Owners below are accountable roles pending named assignment. Each gate requires passing evidence on the same candidate Git revision. Backend state and concurrency proofs use real PostgreSQL.

| Gate | Required pass condition | Owner and required evidence |
| --- | --- | --- |
| FND-01 Compose, CI and migrations | Clean checkout boots frontend, API, worker and PostgreSQL in Compose after Alembic reaches head. Re-running migration and documented seed leaves consistent state. Migration from the prior supported revision preserves seeded records when such a revision exists. | Platform owner. GitHub Actions run with build, migration, schema/fixture checks, readiness and frontend/backend test artifacts. |
| FND-02 Durable intake | With Gemini disabled and again unreachable, 201 follows commit. After API/worker restart the same Submitted ticket, event, audit, run and job are durable in the paused-worker snapshot. Replaying the same key yields the same ID with one set of records. Verified fields, policy and queue start null. | Backend owner. PostgreSQL Pytest report and browser intake/history smoke. |
| FND-03 Scope and direct IDs | Owner and authorized engineer see expected records. Other employee, other queue and cross-tenant identities see zero unauthorized rows and receive 404 on inaccessible direct ticket, message, run or audit resources where exposed. Deny unauthorized write and target selection. | Security/backend owners. Role and resource matrix with Pytest status and zero effects assertions. |
| FND-04 Manual lifecycle and audit | With AI disabled, authorized staff claim, assign, reply, resolve, close and reopen with reasons where required, and users perform permitted transitions. Stale versions conflict. Replay yields one effect and corresponding actor, reason, version and correlation audit. | Backend/support owners. Integration report plus staff queue-to-resolution demo. |
| FND-05 Worker restart, fence and replay | Complete saver spike on pinned stack. Recover a killed worker, reject its later domain, checkpoint and pending-write attempts after takeover, and reconcile a kill between committed foundation step and checkpoint. Assert one logical effect, one step completion and correct next node. | Worker owner. Spike decision record, real-PostgreSQL barrier tests and restart trace with fence and ledger watermark. |
| FND-06 Backup and restore | Restore a synthetic snapshot into a clean isolated database. Compare ticket, audit, idempotency, run, job and ledger records and IDs against the backup point. Resume eligible work once and prove read scopes survive. | Platform owner. Timestamped restore drill, integrity comparisons and smoke report. |
| FND-07 Accessible, refresh-safe routes | Sign-in, employee intake/history/detail and scoped staff queue/detail render the right state on deep link and refresh. Keyboard completes sign-in, intake and staff routing. Cover visible focus, labels, validation, loading, empty, error/retry, status announcements and denied route handling. | Frontend owner. Playwright/Vitest/RTL outputs and recorded keyboard check. |

FND-01–07 cover foundational portions of FR-01–03, FR-08–09, FR-12–13 and NFR-01/04–06. They do not depend on approval screens, RAG, handoff packets or live Gemini. Full release still requires the existing acceptance suites.

## Learning, Git checkpoints and portfolio

At each implementation milestone record a focused Git checkpoint, updated contracts, test evidence, remaining risks and a short learning note. For Phase 2 show request-to-commit, auth, CI/migrations and the recovery drill. For Phase 3 explain retrieval, grounding, eligibility and provider configuration through fixtures and a live Gemini smoke after verification. For Phase 4 explain independent approval, idempotency and receipt recovery via a fault drill. For Phase 5 assemble the technical learning and interview guide, reproducible README, diagrams, dataset and provenance bundle, regression and live test reports, screenshots, presentation, demo video and evidence-based résumé descriptions. Include the hypothetical FDE pilot from [PRD §13](PRD.md). Portfolio owner and Engineering verify links and claims against the actual build.

## Phase 2.2 checkpoint

The application slice contributes Compose startup and migration verification to FND-01 and shell routing, refresh, focus and status announcements to FND-07 and AC-07b. The seven gate definitions above still apply. FND-01 still needs the worker, synthetic seed and hosted CI evidence. FND-07 still needs sign-in, employee and scoped staff workflows and the corresponding accessibility checks. FND-02 through FND-06 remain open.

Learning note. Liveness answers whether FastAPI can respond. Readiness also verifies PostgreSQL and schema state, so the browser can distinguish a running API from a platform that can serve database-backed requests.

## Phase 2.3 authentication and workspace checkpoint

This slice implements the session boundary for NFR-01–02, the local identity and grant seed portion of FR-13, and role-specific signed-in navigation for FR-03, NFR-06 and AC-07b. It exercises the workspace projection subset of AC-04b. FND-01 gains migration and additive seed replay, with the worker and hosted CI evidence outstanding. FND-03 gains anonymous, role, current grant and direct queue checks. Ticket, message, run, audit and target authorization evidence is outstanding. FND-07 gains sign-in and role workspace deep links, refresh, history, keyboard and mobile evidence. Ticket intake, history, detail and keyboard staff routing are outstanding. FND-02 and FND-04–06 remain open.

The session cookie proves possession of a short-lived credential. The database still decides what that credential can access on every protected request. A useful regression boundary is revoking a grant while the session remains valid and verifying that the next request loses access.

## Phase 2.4 ticket checkpoint

This slice contributes to FR-01, FR-02, FR-03, FR-09 and FR-12, NFR-01, NFR-02, NFR-04 and NFR-06, and the manual foundation subsets of AC-04b, AC-05a/b and AC-07b. Intake persists queued work and manual assignment fences it. The Phase 2.5 worker, waits, checkpoint recovery and restore drill still determine later foundation exit. See the [Phase 2.4 evidence](EVALUATION.md#phase-24-ticket-verification-checkpoint).

Learning note. The client version prevents silent overwrites. The transaction lock makes version validation, the state change, and the append-only records one indivisible operation. A command key handles the separate case where the commit succeeded but the client missed the response.

## Phase 2.5 worker checkpoint

Phase 2.5 advances FR-01, FR-02, FR-12 and NFR-04 and exercises the foundation recovery mechanisms used by AC-03b and AC-05. The deterministic intake graph records one durable step and reconstructs its next node after job takeover. The [Phase 2.5 evaluation checkpoint](EVALUATION.md#phase-25-worker-verification-checkpoint) records the gate evidence. The next workflow slice should implement and prove durable human waits and continuation races before provider-backed work.

## Phase 2.6 durable waits checkpoint

This foundation slice covers the clarification subset of WF-01, FR-02, FR-08, FR-09 and FR-12, and the durability and authorization mechanisms used by AC-01a, AC-03b, AC-05 and AC-07b. See [Phase 2.6 evidence](EVALUATION.md#phase-26-foundation-verification). Confirmation, proposal review and approval waits depend on their workflow slices. Registered target binding, diagnostic permissions, simulated integrations and governed mutation remain later work.

## Phase 3 evidence retrieval checkpoint

The additive evidence migration, synthetic import, embedding backfill, and retrieval primitives advance FR-06 and the database-level scope portion of AC-06. See the [observed evidence](EVALUATION.md#phase-3-evidence-storage-and-search-checkpoint). The ticket workflow, employee and engineer projections, held-out evaluation, and original-stack upgrade remain open. The VPN simulated diagnostic and governed unlock approval and execution remain Phase 4.

## Phase 3 investigation preview checkpoint

The opt-in durable investigation now connects the provider, retrieval, clarification, cited self-help, explicit confirmation and engineer handoff. See the [verification record](EVALUATION.md#phase-3-investigation-verification) for the verified paths and remaining release work. The original deployment stays outside this preview.


## Phase 3 investigation and handoff candidate

The candidate extends FR-04, FR-07, FR-08 and FR-12 with bounded paraphrases, a scoped engineer continuation and a richer handoff. It exercises parts of AC-02, AC-05, AC-06 and AC-07 in isolated PostgreSQL and Edge. Approved knowledge versions now own the provider input vocabulary and action eligibility. The EVAL-120 review draft is outside development data and awaits independent adjudication and completed fixture setup. At that checkpoint the release was gated on frozen evaluation and safety verification. Phase 4 simulator work was deferred.

## Phase 3 release closure

**Completed 13 December 2026.** The owner approved release for evaluated commit `aaae42b` and the documented configuration. Independent60 passed all 15 original gates and every required workflow observation. The Phase 3 release hold is lifted for that configuration. See the [release record](PHASE-3-RELEASE.md) for limitations and exceptions. Phase 4 is a separate milestone awaiting implementation authorization.
