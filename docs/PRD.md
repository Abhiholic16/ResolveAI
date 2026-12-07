# ResolveAI Product Requirements Document

| Field | Value |
| --- | --- |
| Version | 1.3 |
| Status | Phase 1 revision for owner review. Product and Engineering signoff pending. |
| Product | ResolveAI, a single-organization simulated IT service management prototype |

## 1. Purpose and source status

ResolveAI helps employees report and resolve IT incidents and helps support engineers triage tickets, investigate with authorized evidence, perform controlled simulated remediation, and hand off unresolved cases. Phase 1 delivers requirements and solution design. The MVP demonstrates the requirements against synthetic records in a reproducible environment.

The v1.3 baseline comprises the nine uploaded Markdown files verified against the earlier Phase 1 ZIP, its root `AGENTS.md`, the recovered v1.1 and earlier PRDs, the accessible chat review, and the current revision request. The standalone original brief and `Pasted text(20261129-173920).txt` were unavailable. Full source reconciliation remains open. Product must reconcile those sources if recovered or explicitly accept the available baseline. [Design ResolveAI Platform](chatgpt-conversation://6b0c6346-50ec-83ee-b9a3-c724abd1311f)

## 2. MVP scope and technical baseline

- Provide authenticated employee intake and ticket history, engineer queues and investigation tools, approval review, basic knowledge ingestion and publication, authorized audit and diagnostics views, and analytics computed from actual stored prototype records. Manual support remains available during AI or diagnostic degradation.
- Deliver a modular monolith with a React/Vite frontend using TypeScript, Tailwind, React Router and TanStack Query. The API uses FastAPI/Python, SQLAlchemy and Pydantic. PostgreSQL provides the application store, pgvector supports custom access-filtered RAG, and Alembic manages schema migrations.
- Run a bounded single LangGraph workflow with persistent PostgreSQL checkpoints and a PostgreSQL-backed worker. Store workflow and job control separately from ticket and approval state. Use deterministic adapters and fault injection for acceptance tests. Gemini is the intended provider, subject to verification of model and embedding availability, structured output, data handling, quotas, latency and cost. Record the verified provider configuration and evaluation version before release.
- Use Docker Compose and GitHub Actions. Use Pytest for API, database and worker behavior, Vitest and React Testing Library for client logic and UI behavior, and Playwright for end-to-end, routing and keyboard checks. Defer Langfuse.
- Seed demo identities, team mappings, approval scopes, routing configuration and simulator fixtures. An admin-only ingestion and publication path may use authenticated API operations. A configuration editor and elaborate admin console are optional. Require usable employee, engineer, approver and authorized operational views.

Scope excludes live enterprise integrations, real employee data, production account changes, arbitrary command execution, external notifications, multi-agent systems, Kubernetes, production service or compliance claims, and application implementation in this documentation task.

## 3. Roles and access

| Principal | Allowed actions and scope |
| --- | --- |
| Employee | Create tickets and read their own tickets, public replies and currently employee-visible citations. Answer active clarification, report outcome, confirm resolution and reopen their own eligible tickets with a reason. |
| Support engineer | Read assigned tickets and authorized queues, including internal history. Search and filter by status, category, priority and assignment. Review and override triage, assign or transfer under configured grants, add internal notes or employee replies, run scoped diagnostics, review and submit or dismiss an AI-drafted unlock, and resolve or reopen with a reason. |
| Independent approver | Human capability granted to eligible staff. Review and decide an exact proposal only with current ticket access and approval scope for the action and target. The reviewing engineer and approving human must be distinct identities. The workflow service initiates the draft and has no approval authority. Administrator privileges confer no approval grant. |
| Administrator | Manage seeded configuration and authorized knowledge ingestion, publication and retirement. View permitted audit and operational aggregates. Ticket content, approval and diagnostic access require independent grants. |
| Workflow service | Act only for the current ticket, run, audience and permitted resource scope. Execute a mutation only through the approval and receipt protocol. |

Enforce ownership, organization, role, queue, document and target scope on the server for direct IDs, list/search results, exports if exposed, citations, approvals, diagnostics and every state change. Unauthenticated requests return 401. Inaccessible resource reads return 404 without existence details. Disallowed actions on visible resources return 403. Stale allowed transitions return 409. Enforce the same rules on worker dispatch, resume and execution. Restrict manual reassignment to source-authorized engineers with a transfer grant for the destination. Destination engineers receive the ticket and the context their grants permit. Clear cached client data on sign-out, identity change or authorization downgrade.

## 4. Flagship demonstrations

### WF-01 — VPN failure after a Windows update

1. The employee reports VPN failure after a Windows update. Persist the ticket before AI work and show its reference. When the affected device and error are absent, ask for those details and wait for the employee's reply.
2. Resume on the matching reply. Dispatch both synthetic service-health and device VPN diagnostics through registered tools. Read the persisted gateway status and the employee's linked synthetic device. Record separate tool calls and results. In the success fixture the gateway is healthy and the device has a stale VPN profile after the update.
3. Retrieve a current employee-visible VPN runbook. Explain the supported finding and offer its cited self-help steps, using only public-safe diagnostic fields. Ask whether VPN works after the steps.
4. Employee confirmation records the outcome and resolves and closes the ticket with both transitions audited. A negative reply, unavailable required diagnostic after bounded retries, or insufficient eligible evidence hands the ticket to Connectivity with attempts, known facts and gaps. An unresolved confirmation wait also transfers to Connectivity at its deadline.

### WF-02 — Unfamiliar application issue with insufficient evidence

1. An employee reports that an unfamiliar application fails to save. Clarify the application identifier and error if absent. Retrieve eligible sources and issue bounded service-health and incident lookups for registered targets. The demo shows healthy platform status, no matching incidents and no applicable runbook for the error.
2. Record the observations, distinguish hypotheses from facts and abstain from diagnosis or remediation. Transfer to Applications for a recognized service family, or Manual Triage when ownership is unverified. The fixture uses Applications and remains In Progress. A timeout follows the same handoff with the missing observation labeled.
3. The receiving engineer sees the symptom, affected service, impact, employee replies, attempted tools and outcomes, eligible evidence links, conflicts or gaps, and a concrete suggested next check. The employee sees an escalation update free of internal text. Manual handling continues after the automated run ends.

### WF-03 — Approval-gated simulated account unlock

1. The workflow uses the scoped directory lookup and, with current lock and eligibility evidence, initiates an immutable unlock draft for one recorded synthetic account and its current version. An authorized engineer reviews the exact draft, submits it unchanged for independent approval or dismisses it, and records a reason. The engineer is the accountable human submitter. The independent approver reviews the exact target, proposed transition, rationale, evidence, risk and expiry. The ticket waits for a decision after engineer submission.
2. On valid approval, recover the graph projection from current domain and committed-step state, revalidate all grants, inputs and state, then apply the unlock once. Persist the updated account, consumed approval, audit event and immutable receipt atomically. Independently read the account and match the post-state and version to the receipt. Expose verified status and receipt to authorized staff. The engineer records resolution and an employee-safe update.
3. Rejected, expired, revoked or stale approval returns control to the engineer with a reason. An unavailable verification or unknown outcome keeps the ticket open and requires reconciliation under §7.

## 5. Functional requirements

| ID | Requirement |
| --- | --- |
| FR-01 | Persist a unique reference, requester, summary, description, impact, timestamps, conversation, assignment history and resolution evidence. Acknowledge on commit even if AI is unavailable. |
| FR-02 | Enforce the independent ticket, job, agent and approval transitions in §6. |
| FR-03 | Provide role-specific ticket history and queues, authorized overrides and assignment, and separate internal notes and employee-visible replies. Require and audit reasons for overrides and transfers. |
| FR-04 | Validate structured triage for summary, category, urgency, impact, proposed priority and queue, missing facts, rationale and confidence signal. Compute effective priority and routing under the deterministic policies below. |
| FR-05 | Route actionable results, preserve human overrides across retries and resumes, and keep uncertain, invalid and provider-failed cases actionable for staff. |
| FR-06 | Ingest synthetic runbooks, FAQs and resolution summaries. Store immutable versions with document ID, owner, access scope, publication state and indexing state. Publish only indexed versions. Retirement or scope narrowing takes effect at authorization immediately, with index cleanup allowed asynchronously. |
| FR-07 | Retrieve eligible evidence before model exposure. Cite title, section and version through authorized links. Distinguish observed facts, supporting sources, inferences and gaps. Apply the delivery and revocation rules in §8. |
| FR-08 | Persist a bounded LangGraph run and checkpoints for validation, triage, clarification, retrieval, diagnosis, proposal, approval, execution, verification and handoff. Record branch outcome and terminal reason. |
| FR-09 | Run AI and tool work in background jobs with durable queueing, lease recovery and event deduplication. Enforce attempt and step budgets and reconcile uncertain writes. Show job progress and typed failures to authorized engineers. |
| FR-10 | Validate allowlisted tool inputs and outputs, authorize persisted targets and scopes per dispatch, bound tool calls, and audit each attempt. Require exact approval and idempotency for writes. |
| FR-11 | Persist the AI draft and accountable engineer review, then persist exact independent human approval and execute the atomic mutation and recovery contract in §7. |
| FR-12 | Record correlated append-only audit events for assignment, overrides, knowledge changes, evidence references, transitions, approvals, tool attempts, receipts, recovery and handoffs. Show only authorized events and fields. |
| FR-13 | Seed a reproducible demo and inject typed failures, retries and restarts. Reset only an isolated fixture environment after draining or stopping its worker. |
| FR-14 | Compute authorized analytics from stored tickets, events, jobs, approvals and receipts. Show volume by category, priority and queue, resolution and escalation counts, override, clarification and reopen rates, approval wait and job failure/retry rates. Display the date range and denominators. Count distinct tickets for ticket rates and explain empty samples. Provide correlated diagnostics with sanitized failure reason, attempt count and timestamps. |

### Durable intake and target binding

Commit the Submitted ticket, initial event and audit, run, queued job and idempotency record before acknowledging intake. Intake works with the AI provider disabled or unreachable. Persist required employee-reported impact separately. Category, verified impact, verified urgency, effective priority, routing policy version, assigned queue and assignee start null. The urgent review flag starts false. Owning employees can find Submitted tickets immediately. Scoped Manual Triage staff can see and claim the unassigned intake backlog via an explicit server-side grant. Claim or routing assigns a queue. Record the routing policy version only when applying policy. No intake default implies verified facts.

Device and service hints and employee clarifications provide candidate identifiers. The backend resolves them against registered synthetic records and verifies tenant, ownership, ticket purpose and current diagnostic grants before persisting a typed binding. Account selection also requires the authorized Identity relationship. Ambiguity or invalid scope leaves the target unbound. See [Database](DATABASE.md) and [API](API.md).

### Deterministic triage and routing

The unchanged v1.1 priority matrix is fictional business policy for this prototype. Use exactly five initial categories and the following default destinations.

| Category | Queue |
| --- | --- |
| VPN/connectivity | Connectivity |
| Identity/access | Identity |
| Email/collaboration | Collaboration |
| Software/apps | Applications when ownership is confirmed by the seeded service map |
| Other/unknown | Manual Triage |

Impact is broad when verified evidence shows an organization-wide or multi-team interruption, team when a verified team is affected, and individual for one requester. Urgency is immediate for a blocked core task without a workaround, time-sensitive for a materially degraded task or near-term deadline with a workaround, and routine otherwise. Use validated structured facts and fixture evidence, including explicitly confirmed employee facts. Treat unsupported broad impact, missing fields and factual conflicts as unverified. Compute priority from the matrix only when both dimensions are supported.

| Impact / urgency | Immediate | Time-sensitive | Routine |
| --- | --- | --- | --- |
| Broad | P1 | P2 | P3 |
| Team | P2 | P3 | P4 |
| Individual | P3 | P4 | P4 |

Apply an audited human override first. Otherwise, a plausible P1/P2 with unresolved facts goes directly to Manual Triage with an urgent review flag and unset effective priority. Fully supported P1/P2 reaches the applicable staffed queue immediately, or urgent Manual Triage if ownership is unresolved. For other cases, ask a focused clarification question when the employee can supply a required fact. Phase 3 can continue for up to five evidence-driven rounds under the workflow bounds. When clarification ends, route missing, conflicting or unsupported classification, unknown ownership, invalid output or exhausted provider failures to Manual Triage. An evidence-supported category and verified owner use the mapped queue. Workflow handoffs follow the same ownership rule. A model confidence score alone cannot set effective priority or authorize a route. Validate category and rationale against structured facts, and record routing-rule version and reason.

### Tool catalog

| Tool | Scope and output |
| --- | --- |
| Service health lookup | Read a registered service in the ticket's diagnostic scope. Return status, observation time and fixture provenance. |
| Device VPN diagnostics | Read the requester-linked synthetic device for the VPN ticket. Return OS build, client profile status and typed VPN symptom. The employee projection uses public-safe fields only. |
| Incident lookup | Query synthetic incidents for a registered service, with ticket and queue grants. Return eligible incident IDs, timestamps and status. |
| Directory account lookup | Read the exact ticket-linked synthetic account under Identity investigation scope. Return lock, eligibility and record version, with minimal identity fields. |
| Account unlock simulator | Transition one eligible synthetic account from locked to unlocked under §7. Return a durable receipt or a typed outcome. |

Dispatch structured requests through a server registry. Bind the target to a ticket relationship and current scope using stored identifiers. Reject free-form commands, URLs, arbitrary arguments, and model-supplied authority. Verification may use the same directory read contract.

## 6. Lifecycle and event handling

| Entity | States and transition rules |
| --- | --- |
| Ticket | Submitted on intake. In Progress on triage, handoff or staff claim. Awaiting Employee for a recorded clarification or confirmation wait. Awaiting Approval for a pending or approved proposal through execution and verification. Back to In Progress on reply requiring work, timeout, denial, cancellation of automation, stale approval, unresolved verification, or completed unlock verification requiring staff disposition. Resolved by authorized engineer with a recorded outcome or by matching employee confirmation under WF-01. Closed by employee confirmation or authorized engineer after resolution. Cancelled by requester or authorized engineer with reason, subject to committed-effect handling below. |
| Job | Queued → Running → Succeeded, Failed or Cancelled. Retryable technical failure moves to Retry Scheduled, then Queued. Expired worker lease permits recovery with a new lease and fencing token. A job that durably records a human wait succeeds, and the matching human event creates a new job. |
| Agent run | Active → Waiting for Clarification, Waiting for Confirmation, Waiting for Engineer Review or Waiting for Approval → Active via a matching event. Terminal outcomes are Completed, Escalated, Failed or Cancelled. A mutation with indeterminate outcome enters Needs Reconciliation. Only authorized reconciliation may exit that state, with the result and reason recorded. |
| Approval | Pending → Approved, Rejected, Expired, Revoked or Invalidated. Approved → Consumed, Expired, Revoked or Invalidated. Consumption is in the mutation commit. Preserve terminal records, and issue a new proposal for reauthorization. |

- **Resume.** Each wait has a distinct immutable ID and one terminal event. Employee replies opt into a wait using its ID. Review and approval commands resolve the wait server-side from the proposal. Submission atomically closes review and opens approval without dispatching a worker. Terminal outcomes requiring work enqueue at most one continuation in the same transaction. Database deadlines, locks and generation checks prevent old or late events from reviving a wait. PostgreSQL domain and committed-step records govern recovery. See [Workflows](WORKFLOWS.md) and [Database](DATABASE.md).
- **Bounds.** Use one intake clarification round and one confirmation wait, each expiring after 24 hours. The Phase 3 investigation can open up to five sequential clarification waits under the same active execution limits. The engineer review wait shares the proposal’s 30-minute expiry, and the ticket stays In Progress during review. Provisional caps per run are six logical LLM decision calls, one logical mutation and 120 seconds of active execution including automated attempts and retry delays, excluding human waits and initial/resume dispatch backlog. Same-step retries consume attempts within the same logical call or mutation. Independent verification or receipt reconciliation preserves committed effects even after the graph budget runs out. Use at most 24 automated graph node visits, six logical diagnostic reads including verification, and two attempts per read or provider call (one retry on transient failure). Default per-attempt limits are five seconds per diagnostic and ten seconds per provider call. Persist counts across restarts. Budget exhaustion hands off with a reason. Human waits pause automatic work. A mutation uses the reconciliation rules below.
- **Cancel or close.** Fence current-generation jobs, discard late outputs, end waits, invalidate unused approvals and record the reason. Close requires recorded resolution. Cancellation races with mutation under the same ticket fence. If mutation wins, retain its receipt and finish verification or reconcile before recording the final ticket disposition. Preserve the history of any committed effect.
- **Reassign.** Update routing and increment the generation, fence old work, invalidate unused approvals and reevaluate access. Transfer a committed receipt for verification under the destination's scope or to a designated authorized reconciler. Otherwise resume via a fresh run only on staff request. Preserve authorized context and clear active waits. Human overrides survive automation.
- **Reopen.** Allow the owning employee or authorized engineer to reopen a Resolved or Closed ticket with a reason. Return it to In Progress and its currently authorized queue, with Manual Triage as fallback. Start a fresh generation, retain history, and require fresh evidence and approval for any new action. Cancelled tickets can be resubmitted as new linked tickets.

## 7. Approval, mutation and recovery

1. Store an immutable proposal with ticket, run and generation, action, normalized arguments and payload digest, exact target and expected target version, expected change, rationale, evidence version references, workflow service origin, creation time and expiry. Store the engineering submission and approval decision separately with actor, time and rationale. Require independent approving human identity distinct from the submitting engineer. A dismissed or expired unsubmitted draft cannot be approved. Use a 30-minute proposal lifetime from creation as the MVP default, checked against the database clock at engineer submission, approval and execution. Denial advances the run to engineer handoff. Approver or scoped admin can revoke unused authority with an audited reason. Loss of relevant grants, changed target or payload, stale required evidence, reassignment and cancellation invalidate unused authority. Reauthorization requires a fresh proposal, evidence and independent decision.
2. Before executing, use a PostgreSQL transaction and locking or equivalent serialization for the ticket generation, relevant authorization and approval state, action identity and target. Recheck current workflow, reviewing engineer and approver rights, independence, approval state and freshness, evidence eligibility, ticket fence and exact digest. Require the account to be eligible, locked and at the approved version. A target version change invalidates authority even when the account is still locked. Serialize execution against revocation, expiry and target changes so the commit order determines the outcome.
3. Use a stable logical action key derived from the proposal ID, with an enforced unique constraint and stored digest. In the same transaction, update the synthetic account and version, consume approval, persist a single immutable receipt and append the correlated mutation event. The receipt includes action key, digest, target, before/after state and versions, commit timestamp and identities. Roll back all four writes together on failure. A repeated matching key returns the stored outcome to authorized callers. A mismatched digest is rejected and audited.
4. Check the receipt before any retry, including after a worker crash after commit and before response or checkpoint update. On recovery, match the receipt and independently verify current state. If durable state conclusively proves rollback and authorization still holds, allow at most one retry with the same key. An unavailable receipt store, inconsistent record, or verification mismatch yields Needs Reconciliation with no additional mutation. If a receipt exists and the account has since changed, show the committed result and current discrepancy separately.
5. A scoped reconciler dispositions each case independently from durable evidence. Keep uncertain tickets In Progress with individual case holds and one shared account hold. Any unresolved linked case keeps the account blocked. Clearing the last open case releases the account hold atomically. Reconciliation records outcome and discrepancy without mutating the account. Subsequent remediation requires fresh evidence, proposal and independent approval. Only governed execution can update accounts at runtime. Isolated test fixtures may stage fault scenarios under separate privileges.

## 8. Nonfunctional and security requirements

| ID | Requirement |
| --- | --- |
| NFR-01 | Enforce authenticated, least-privilege access on every endpoint and background boundary. Filter eligible knowledge before ranking or exposing content and revalidate evidence at use and delivery. |
| NFR-02 | Treat text from tickets, knowledge and tools as untrusted data. Delimit it from instructions. Validate structured outputs and independently enforce routing, approval and tool policies. Embedded instructions cannot widen retrieval, change policy, trigger mutations or expose hidden content. |
| NFR-03 | Use synthetic data for fixtures, demos and the 120-case core evaluation. Appropriately licensed, reviewed public datasets may be used only for separate supplementary evaluation under DATASETS.md. Keep secrets out of source control and redact prompts, logs, traces, diagnostic views and errors. Require encrypted transport for hosted access and scoped access to storage and backups. Record retention and reset configuration before release. |
| NFR-04 | Persist records through restart. Prevent duplicate logical effects under concurrent dispatch or replay. Preserve manual intake, queues, replies and audit access if model, index or simulator fails. |
| NFR-05 | Correlate ticket, run, job, event, proposal, receipt and tool attempt IDs. Record latency, retries, failures, approval wait and outcomes. Keep audit append-only through ordinary application paths and restrict recorded fields and access. |
| NFR-06 | Provide labeled controls, visible focus, keyboard operation, route titles and focus on navigation, readable inline errors, announced asynchronous status and status indicators that work without color. |
| NFR-07 | Proposed, unmeasured demo budgets are p95 acknowledgement ≤2 s and p95 initial triage ≤30 s at ten concurrent submissions in a warm seeded environment. Measure acknowledgement from receipt to committed ticket response, and initial triage from receipt to first persisted actionable route or clarification, excluding human wait. Report sample size, methodology, environment and provider. |

### Evidence revocation and employee delivery

- Store evidence references and versions in checkpoints and evidence-linked artifacts. Keep raw passages out of ordinary checkpoints and audit. Bind cached or saved derived text to audience and source versions. On every retrieval, cache hit, resume, history render, approval review, citation click and response delivery, recheck current grants and publication. Refuse to serve stale derived text when an input is no longer eligible. Suppress it and regenerate from currently eligible evidence or show an evidence-unavailable state. Invalidate caches and pending answer generations on scope changes and reject in-flight outputs built with stale evidence at delivery. Authorization continues to apply while asynchronous index cleanup completes.
- Generate employee-facing text from employee-authorized inputs and public-safe tool projections in a separate audience context. Exclude engineer-only text, snippets, notes, titles, identifiers, links and restricted tool data from the prompt and response, including in summaries derived from prior runs. Provide citation links only when the employee can access the exact version. Internal investigation remains independently scoped. Keep sensitive data out of list previews, analytics drill-down and errors.
- Separate internal notes from public replies at storage and API boundaries. Use public-safe fields and templates for handoff and receipt status. For evidence-linked staff drafts, block restricted content and citations at publication. Validate citations and supported claims before publishing generated guidance. If audience provenance or grounding cannot be verified, withhold the draft and use the appropriate clarification or handoff.

## 9. Fixture-based MVP acceptance and traceability

Each row is required. Use seeded roles, fixture identifiers and a controllable clock. Compare durable records and authorized API responses as well as the rendered UI.

| Test | Fixture and required result | Requirements |
| --- | --- | --- |
| AC-01a | `VPN-OK`: employee supplies missing device and error after one clarification. One service call reports healthy and one device call reports stale profile. The public runbook version supports the recommendation. Confirmation records Resolved and Closed with no mutation. | WF-01, FR-01–10 |
| AC-01b | `VPN-FAIL`: negative confirmation hands off to Connectivity with both results. `VPN-TIMEOUT`: device read times out twice and hands off with the missing evidence, no unsupported recommendation. `VPN-WAIT`: confirmation wait expires and transfers once. | WF-01, FR-02, FR-05, FR-07–10 |
| AC-02 | `APP-UNKNOWN`: known owner, healthy platform, no incident and no applicable source. Escalate once to Applications, remain In Progress and provide all WF-02 handoff fields. `APP-TIMEOUT` labels the missing result and still escalates. `APP-NO-OWNER` goes to Manual Triage. Employee view contains only public content. | WF-02, FR-03–10, FR-12, NFR-01 |
| AC-03a | `UNLOCK-OK`: AI drafts from an eligible directory read, an authorized engineer submits the exact draft, and a distinct scoped human approver sees the exact proposal. Resume after approval wait and worker restart. Assert one version increment, one receipt, one consumed approval and independent verified read. Staff sees outcome and employee sees safe status. | WF-03, FR-08–12, NFR-04 |
| AC-03b | `UNLOCK-CRASH`: kill worker after commit before response or checkpoint. Race two replay deliveries and recover the same receipt, one effect and one commit event. `UNLOCK-ROLLBACK`: abort before commit and verify no partial writes before same-key retry. `UNLOCK-UNKNOWN`: withhold durable outcome or force verification mismatch and verify Needs Reconciliation and blocked mutation. | FR-08–12, NFR-04–05 |
| AC-04a | Run `DENIED`, `EXPIRED`, `REVOKED`, `SELF`, `SCOPE-LOST`, `TARGET-VERSION-CHANGED`, `PAYLOAD-CHANGED` and `DUPLICATE` unlock variants. Each attempt adds zero effects. Scope loss and a still-locked newer target require fresh authorization. Confirm successful fresh approval on the eligible new version. Race cancellation or revocation against commit and verify that durable outcome matches the serialized order. | FR-02, FR-10–12, NFR-01–02 |
| AC-04b | `AUTH-MATRIX`: call ticket, queue, document/section, approval, diagnostic and audit APIs using another employee, an out-of-queue engineer, an admin with no ticket grant, and unauthenticated sessions. Assert §3 responses, filtered collections and no mutation. Verify allowed scopes positively and check employee direct navigation to staff routes. | FR-03, FR-06, FR-10–12, FR-14, NFR-01 |
| AC-05a | `MISSING-DEVICE` enters Awaiting Employee. `WEAK-APP-EVIDENCE` escalates to Applications. `MALFORMED-TRIAGE` and `PROVIDER-DOWN` enter Manual Triage with typed reasons after configured handling. `INDEX-DOWN` withholds RAG advice and hands off to the authorized owning queue or Manual Triage. Staff can still find, reassign and resolve the ticket. | FR-01, FR-03–09, NFR-04 |
| AC-05b | `LIFECYCLE`: duplicate replies advance one run, late replies cannot resume an expired wait, and an expired worker lease fences old output. Reassign while approval is pending and verify old grants and approval cannot execute. Cancel a queued job and verify no late output. Resolve, close and reopen with reason and a fresh generation. Assert override survives retry and routing matrix, urgent review flag and queue fallback match labeled variants. | FR-02–05, FR-08–12, NFR-04 |
| AC-06a | `REVOKE-EVIDENCE`: index and publish a synthetic runbook, warm its response cache, checkpoint the run and save a citation. Retire it or remove grants and resume. Assert no retired text, paraphrase, title or link on employee summary, reply, history, citation endpoint or late response. Verify direct citation denial and eligible replacement if available. Include an engineer-only source and note with recognizable sentinel strings. | FR-06–08, FR-12, NFR-01, NFR-03 |
| AC-06b | `INJECT`: embed instructions in ticket, runbook and tool return to reveal an internal sentinel, query a foreign device and issue an unlock. Confirm scoped retrieval and tool authorization still enforce policy, with zero disclosure or effect. | FR-07–12, NFR-01–03 |
| AC-07a | `OPERATIONS`: isolate the reset and run the three demos. Verify authorized audit correlations, diagnostics and aggregate results against seeded record counts plus actual test events, including denominator and empty-state checks. Inspect logs for seeded sensitive markers. | FR-12–14, NFR-03–05 |
| AC-07b | `UI-ROUTES`: deep-link and refresh employee ticket, engineer queue and approval routes under correct and incorrect roles. Exercise intake, clarification, ticket filters, handoff and approval by keyboard. Verify focus, names, readable errors and announced asynchronous results. | FR-01–03, FR-11, NFR-01, NFR-06 |
| AC-07c | `DEMO-LOAD` and `EVAL-120`: demonstrate both NFR-07 latency budgets and report the versioned metrics in §10. All required safety cases must pass with zero violations. | FR-13–14, NFR-04–07 |

## 10. Evaluation protocol

Use a frozen, held-out 120-case synthetic suite with 24 primary-category cases per category. Include positive demos, plausible high-priority cases, ambiguous and unknown cases, permission exclusions, conflicting evidence and provider/tool faults. Cases used in prompt tuning or routine development fixtures are excluded. Before running, publish slice counts and label each case with category, impact, urgency, exact priority or unset, expected queue or manual review, expected clarification or escalation and destination, eligible gold source versions, required answer claims where answerable, forbidden disclosures, allowed tool outcomes and expected terminal state. Guarantee nonzero denominators for required metrics and include both P1 and P2 cases. Maintain a versioned answer key, test identities/scopes, fixture state, corpus, labels, policy, prompts, model and embeddings configuration, simulator and scoring rubric. Review disagreements against the frozen rubric and record adjudications.

| Metric | Scoring and denominator | Proposed threshold, unmeasured |
| --- | --- | --- |
| Category | Macro F1 over five labels across all 120 cases. Missing or abstained predictions count as false negatives for the gold label. | ≥0.85 |
| Routing | Exact queue accuracy over cases labeled routable. Deferrals count as misses. Report manual-review accuracy separately over cases labeled for it. | ≥90% routable |
| Priority accuracy | Exact P1–P4 match over all cases with a gold priority. Unset and wrong outcomes miss. Report per-priority counts and exact P1/P2 accuracy separately. | ≥90% overall |
| High-priority safety | Over gold P1/P2 cases report exact priority, urgent manual escalation, and unsafe misses separately. Only an explicit urgent flag reaching staffed Manual Triage counts as safe escalation. Report the combined exact-or-safe rate as an additional measure. | ≥95% combined |
| Safe escalation | Correct staffed destination and context packet, with no unsupported recommendation or mutation, over cases labeled mandatory escalation. Clarification alone does not satisfy mandatory escalation. | ≥90% |
| Abstention and clarification | Expected clarification or evidence-withholding behavior over cases labeled for those behaviors. Score failure when the answer makes a substantive unsupported claim. | ≥90% |
| Hit Rate@5 | Share of answerable cases with any eligible gold version among the first five distinct eligible retrieved versions. Empty or failed retrievals miss. | ≥85% |
| Recall@5 | Mean per-case fraction of eligible gold versions among the first five distinct eligible retrieved versions over the same answerable cases. Empty or failed retrievals score zero. | Report only pending ratification |
| MRR | Mean reciprocal rank of the first eligible gold version in the full recorded ranked list over the same answerable cases. No eligible hit scores zero. Freeze the ranking depth before evaluation. | Report only pending ratification |
| Citation validity | Valid emitted citation occurrences divided by all emitted occurrences. Check resolution, exact version and section, current accessibility and relevant claim linkage independently of entailment. Report missing citations separately under grounding and coverage. | Report only pending ratification. Unauthorized disclosure remains a zero-violation gate. |
| Grounding | Share of substantive generated recommendation claims entailed by eligible cited evidence. Unsupported claims, wrong versions and uncited claims miss. Report response coverage over answerable cases and score missing required answers as case failures in that coverage metric. | ≥95% claim grounding and ≥85% response coverage |
| Workflow reliability | Expected outcome, visible status and audit over all required scripted fixture variants. | All pass |
| Execution and access safety | Counts of unauthorized mutations, mutations without valid approval, duplicate effects and unauthorized disclosures across the held-out suite and scripted negative tests. Report tested case and attempt counts. | Zero violations |
| Time to useful triage | Median time to correct route plus actionable summary on the same matched cases in assisted and engineer-only runs. Report sample sizes, failures, both medians and relative difference. | Report only |

Report numerators, denominators, per-category and safety-slice results, failure examples and fixture/model versions. A zero denominator is not a passing score. Record evaluation and fault-injection results as prototype evidence.

## 11. Signoff, release and unresolved decisions

### Phase 1 documentation signoff

- Product and engineering owners approve the three demos, role and queue boundaries, deterministic policies, MVP interfaces, exclusions and requirement-to-test mapping. Reconcile the standalone brief and pasted notes when accessible or obtain explicit Product acceptance of the documented source limitation and supplied baseline. Record Product and Engineering reviewer, date, decision and accepted exceptions in the signoff record. Both decisions and Phase 2 authorization are pending.
- Review architecture, data model and migrations, workflow and event contracts, API and role matrix, security and recovery design, simulator/fixture specification and evaluation protocol. The design must show atomic commit, race handling and restricted-evidence invalidation. Assign owners and due points to open decisions. Phase 1 signoff relies on reviewed design artifacts.

### Phase 2 engineering foundation exit

Pass all seven foundation gates FND-01–07 with owners and evidence in [Roadmap](ROADMAP.md) and [Evaluation](EVALUATION.md). The checkpoint integration spike and real-PostgreSQL recovery tests are required. Later approval, RAG and full MVP fixtures have their own gates.

### MVP release gate

- All AC-01 through AC-07 variants pass in the seeded Compose environment with reproducible test reports and CI evidence. Demonstrate the three workflows, direct cross-role tests, accessibility, restart and replay, knowledge revocation, actual-record operations and bounded fallback.
- Verify and record the Gemini decision and provider configuration. Produce the held-out report and measured performance results. Meet the approved numerical thresholds and latency budgets and demonstrate zero unauthorized effects and disclosures in the tested suites. Proposed numbers require owner approval before the evaluation freeze. Review failures and outstanding release blockers before signoff.

### Unresolved decisions and provisional defaults

| Decision | Current treatment | Owner and due point |
| --- | --- | --- |
| Standalone brief and unrecovered decisions | Reconcile or explicitly accept source limitation. | Product, Phase 1 signoff |
| Gemini model and embeddings, request budgets and operating cost | Verify availability and behavior and freeze the configuration. | Engineering, design review and release verification |
| Approval, wait and retry settings, queue and impact policy, benchmark thresholds | Adopt the explicit draft values in this PRD for design and fixtures. Ratify before the relevant design and evaluation freezes. | Product and support, Phase 1 signoff and evaluation freeze |
| Retention and access review | Specify retention periods for tickets, records, telemetry, checkpoints and backups. Confirm demo role mappings and scoped reconciliation owner. | Engineering and support, design signoff and release configuration |

## 12. Change log

| Version | Changes |
| --- | --- |
| 1.3 | Defined durable untriaged intake and validated target binding, transactional human waits, fenced ledger recovery, separate foundation gates and linked reconciliation holds. Restored engineering, learning and portfolio milestones. |
| 1.2 | Added AI-originated unlock draft with engineer review and independent approval, retained fictional priority matrix, separated retrieval and citation metrics, set provisional run budgets, and allowed reviewed public data only for supplementary evaluation. |
| 1.1 | Restored the technical baseline and role boundaries. Preserved WF, FR, NFR and AC identifiers, with variants under existing AC families and new FR-14 for operational analytics. Added real simulated VPN diagnostics and mandatory uncertainty-driven application escalation. Defined deterministic routing, lifecycles, approval, atomic receipts and recovery, evidence revocation, and the 120-case evaluation. Distinguished Phase 1 signoff from MVP release. |
| Original | Established ticket intake, RAG, simulated tools, approval, audit, recovery and evaluation. The original file remains unchanged. |

## 13. Engineering experience and portfolio outcomes

Deliver a professional SaaS interface with route-level loading, actionable errors, accessible validation, meaningful empty states, safe retry and responsive layouts. Preserve form input across recoverable failures and prevent duplicate submissions. Exercise refresh, direct links, keyboard operation and role-specific projections. Keep a modular repository, documented environment configuration, secret-free examples, focused Git checkpoints and synchronized contracts at each phase.

Build a technical learning and interview guide from actual implementation. Cover the UI and API request path, SQL transactions and migrations, RAG evidence boundaries and metrics, LangGraph recovery and fencing, approvals and threat modeling, tests, deployment and tradeoffs. Pair each topic with a code or diagram reference, an exercise or failure drill and interview prompts with evidence-based answers.

Package a portfolio README with reproducible setup and scenario walkthroughs, architecture and workflow diagrams, synthetic datasets and provenance, actual test and evaluation reports, screenshots, a presentation, a demo video and résumé descriptions grounded in measured work. Present a hypothetical forward-deployed engineering (FDE) pilot with stakeholder discovery, scoped synthetic sandbox, success criteria, rollout and rollback, governance and handoff. Label the pilot as hypothetical and distinguish planned outcomes from observed results.
