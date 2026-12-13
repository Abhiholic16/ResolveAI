# ResolveAI architecture

_Phase 1 package v1.3 · Design for owner review._

Design baseline, Phase 1. [Product requirements](PRD.md) govern scope and IDs.

## Runtime and module boundaries

```text
Browser → same-origin frontend and /api/v1 → FastAPI modular monolith
                                                   ↕
                                              PostgreSQL + pgvector
                                                   ↕
                                           persistent worker process
                                             ↙            ↘
                                      LangGraph       provider adapter
```

The web API and worker run the same Python application image with different entry points. The worker polls PostgreSQL for jobs and owns graph invocation, indexing and recovery. The simulator is a Python module with PostgreSQL tables in the same database. Its only writes to synthetic accounts go through the approval execution service. Postgres is the durable authority for all operational state.

| Module | Owns and exposes |
| --- | --- |
| Web | React/Vite, TypeScript, Tailwind, React Router and TanStack Query. Employee intake and history, engineer queue and case, approver inbox and exact review, and authorized knowledge and operations views. |
| Identity and policy | Sessions, organization, queue, ticket, evidence, diagnostic and approval checks. Shared by API and worker. Returns filtered projections as well as allow/deny decisions. |
| Tickets and triage | Intake, conversation, assignments, lifecycle, deterministic priority and queue resolution, override persistence and handoff. |
| Knowledge | Ingest, version, index, publish, retire and authorize sources. Builds audience-scoped retrieval and evidence references. |
| Workflow and jobs | One LangGraph, typed state and budgets, event-driven continuation, PostgreSQL leases and checkpoints. No direct domain writes from graph nodes. |
| Simulator and tool registry | Validated read adapters and one governed account mutation entry point. Synthetic runtime records live in PostgreSQL. Fault-state writes require an isolated test harness and separate privileges. |
| Approvals and receipts | AI draft storage, engineer review, independent approval, execution, verification and reconciliation. Exposes services, not generic tool execution. |
| Audit and operations | Append-only correlated events, scoped diagnostics and record-based aggregate queries. |

Domain services own transactions and are shared between HTTP handlers and worker nodes. Pydantic validates external inputs and model outputs. SQLAlchemy repositories own persistence queries. Alembic owns schema and extension changes. Infrastructure adapters depend on domain interfaces. Feature modules call published services, with ticket and authorization transactions coordinated at the application layer. UI routes use typed DTOs and refetch durable state using bounded polling while work is outstanding. Ticket reads and manual actions stay available when inference, indexing or simulated diagnostics are degraded.

## Data paths

1. Intake runs a short transaction that creates the ticket, first audit event, run and queued job. The UI acknowledges the committed reference immediately, including with AI disabled. The transaction persists reported impact separately from null verified triage, policy and queue fields. The backend subsequently resolves hints to eligible typed bindings.
2. A worker claims a job with a lease and fencing token, loads the run and current generation, and checks authorization. LangGraph checkpoints use run UUID as thread ID. The domain and step ledger decide whether to reuse a result, schedule a continuation or stop. See [Workflows](WORKFLOWS.md) and [Database](DATABASE.md).
3. Knowledge ingestion accepts synthetic content from authorized admins, records provenance, splits by section and computes embeddings with a pinned configuration. The indexing job can retry per version. Publication requires complete embeddings. Retrieval materializes eligible chunks for the actual audience and scope, ranks that set by pgvector distance with a stable tie breaker, and deduplicates version ranks for evaluation. The application owns this custom RAG pipeline. Use exact filtered search at prototype scale. Keep ACL and publication checks authoritative on every read, including if indexing is behind.
4. Employee generation and UI delivery use their own authorized evidence projection and public-safe diagnostic fields. Staff evidence and conversation remain separate. Response assembly carries dependency references and revalidates them immediately before emission.
5. Account unlock flows from AI diagnosis to immutable draft, engineer submission, independent approval, transactional simulator write, and an independent read. Reconciliation can proceed outside graph budgets only to ascertain a prior outcome. Details in [Security](SECURITY.md).

## Provider and deployment

Gemini is the intended provider. Bind generation and embeddings through distinct adapters with typed errors, disabled implicit retries and explicit timeouts. During the provider spike verify an actual project's available stable generation and embedding models, supported output schemas, embedding dimension, timeout behavior, data terms, rate limits and cost. Pin project tier and model identifiers plus prompt, embedding and policy versions in release evidence. Deterministic fixture adapters remain selectable without credentials. [Google Gemini API documentation](https://ai.google.dev/gemini-api/docs) · [Google pricing and data-use table](https://ai.google.dev/gemini-api/docs/pricing)

Compose runs the frontend, API, worker and PostgreSQL with a named database volume. A one-shot Alembic task runs before API and worker readiness. An explicit isolated seed operation populates roles, grants, fixtures and the demo corpus. Bind only the frontend locally by default. Use same-origin reverse proxy for hosted demos and encrypted transport. Require backup/restore and restart smoke checks with isolated synthetic data before release. Keep secrets out of images and GitHub Actions output. Readiness checks database/schema availability without requiring live Gemini. Report worker heartbeat and backlog separately. Avoid microservices, Kubernetes, external broker and extra agents. Defer Langfuse until retention and redaction review.

## Operational read models

Display UTC half-open date ranges and explicit scope. Filter to eligible tickets or authorized aggregate scope before counts. Volume groups tickets created in range by stored category, effective priority and queue at intake cohort reporting time (label current values and show Unclassified/Unset/Unassigned buckets). Resolutions and escalations count distinct tickets with the corresponding events in range. For tickets created in range, override, clarification and reopen rates divide distinct eligible cohort tickets with an event inside that interval by the eligible cohort count. Approval wait measures decision timestamp minus submission timestamp for approved or rejected approvals decided in range, reporting count and median. Job failure and retry rates use distinct jobs created in range and terminal Failed or any retry scheduled by range end, respectively. Return numerator, denominator and null for rates with empty denominators. Diagnostics join IDs, status, typed sanitized failures, attempts and timestamps only as authorized. All calculations use stored records, including for demos. Analytics reads run under a single consistent database snapshot. [API](API.md) · [Evaluation](EVALUATION.md)

## Engineering foundation boundaries

Separate web routes and feature modules, API schemas and routers, domain services, persistence and migrations, worker/graph adapters, simulator and curated fixtures, tests, and documentation. Keep role and audience policy in shared backend authorization. Document typed environment settings and local fixture mode. Validate required settings at startup and inject secrets through environment or deployment secret storage.

Use PostgreSQL domain state and the committed-step ledger as authority. The graph worker rebuilds stale projections from the ledger before running nodes. Every saver and pending-write operation uses the fence transaction described in [Database](DATABASE.md). Phase 2 verifies that boundary before adding AI-enabled workflow paths.

Foundation routes include sign-in, employee intake and history/detail, and scoped staff queue/detail. Restore route state from authorized server reads after refresh. Include loading, empty, error and validation states with visible focus and status announcements. [Roadmap](ROADMAP.md)

## Phase 2.2 application slice

The local stack runs Nginx, FastAPI, PostgreSQL with pgvector and a one-shot migration. Nginx is the only published service. It forwards API requests on the browser's origin and serves the React shell for direct page loads and refreshes. The Overview and System status routes query API readiness. Tickets provides an empty state for future intake and history.

## Phase 3 approved decisions

Use the Google Gen AI SDK with independently configurable generation and embedding IDs. Select stable `gemini-3.1-flash-lite` for low-latency structured decisions and `gemini-embedding-2` with explicit 768-dimensional output. Format asymmetric retrieval queries and documents per Google’s embedding guide and normalize vectors consistently. Use PostgreSQL full-text and exact identifiers plus pgvector cosine. Filter both branches before ranking. Start with 20 candidates per branch and equal-weight reciprocal rank fusion `sum(1 / (60 + rank))`, deduplicate, and take five records with deterministic ties. Allow bounded expansion or reformulation for insufficient evidence. A cross-encoder requires benchmark justification and is disabled by default. Version retrieval settings. [Embedding guide](https://aistudio.google.com/docs/embeddings) · [Generation model](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) · [Pricing](https://aistudio.google.com/docs/pricing)

## Phase 3 evidence storage delta

Migration `0007_evidence` stores immutable organization-scoped document versions, chunk UUIDs and hashes, and per-model embedding rows. Historical tickets index title and problem only and preserve root cause, resolution and outcome as staff payload. Search and direct citation lookup both validate live user/queue scope and authoritative current and revoked state. Lexical and vector candidates use the same eligibility projection before either ranking branch. The default versioned settings use 20 candidates per branch, equal-weight RRF with k=60 and five returned chunks. Sparse results permit one wider lexical pass. Cross-encoder reranking is absent.

The standalone storage slice covers part of FR-06 and AC-06. Generation, publication and API-read integration and the Phase 3 workflow acceptance cases remain open. Chunking preserves paragraph boundaries and uses a conservative UTF-8 byte proxy while offline. Corpus sections are short, so actual 400–500-token chunks and 50-token overlaps remain to be verified with a model tokenizer and longer procedures.

## Phase 3 direct evidence boundary

The ticket and exact citation are read in one repeatable-read transaction. Employees project public KB chunks. Engineers project staff references using the ticket's current queue and live grants. The standalone evidence repository still supports the existing grant-filtered staff queries when no ticket queue is supplied. Ticket-scoped callers supply the queue explicitly and reject unclaimed staff tickets before fetching a chunk.

## Phase 3 investigation preview

The opt-in Phase 3 version uses the same queue, lease, renewal, fence, budget and checkpointer as the foundation graph. PostgreSQL allocates one durable investigation reservation per run. A takeover after reservation without a committed result goes to manual review. A takeover after the step commit rebuilds the graph from the ledger and can open the wait without replaying the provider operation. The provider runs outside PostgreSQL transactions.

Only four exact reviewed individual reports or matching clarification replies are eligible for the provider in this preview. Gemini sees the reviewed report and the approved public procedure. The worker checks its structured category, action, citation and missing facts. Publication and confirmation revalidate that exact procedure. A changed or retired citation suppresses guidance on the next read. The engineer view queries the current queue under the current engineer's grants and does not use its historical records as employee context.


## Phase 3 investigation and engineer assistance

The Phase 3 graph uses `backend/app/worker.py` for fenced dispatch and `backend/app/worker_investigation.py` for decisions. Scoped, current knowledge sections declare applicability using approved service phrases, scoped facts, exclusions, authority, risk and confirmation. The worker forms a reviewed public query from matched facts. PostgreSQL runs lexical matching on those facts and semantic matching against a 768-dimensional query vector from Gemini Embedding 2. Cosine distance orders the vector candidates. Hybrid search fuses the initial top 20 from each method with equal-weight reciprocal rank fusion and a rank constant of 60, then returns at most five records. The search can run one broader lexical pass to fill a short result list.

The released implementation supports up to five distinct clarification waits. Each accepts an explicit employee reply or, when queue access permits, a verified internal engineer suggestion, and has one terminal event and one continuation. A staff suggestion is checked again against current queue access when the worker consumes it. The worker retains ticket facts through checkpoints and the database ledger. Only a current approved guide and an applicable structured decision can lead to suggested self-help. Publication and citation reads repeat scope checks. Resolution requires matching employee confirmation while the procedure citation is still eligible.

The staff handoff projects the current ticket overview, committed steps, wait outcomes, escalation reason, an optional uncalibrated model confidence estimate, live citation checks and queue-scoped historical matches. Employee views use the public investigation projection.

The evaluated Phase 3 configuration uses Gemini 3.1 Flash-Lite, Gemini Embedding 2 with 768 dimensions, PostgreSQL 17 with pgvector, and the bounded investigation graph. The [release record](PHASE-3-RELEASE.md) identifies the approval and remaining limits. Reviewed matching determines eligibility before the provider sees case facts. Exact citation authorization is rechecked before guidance and employee-confirmed resolution.
