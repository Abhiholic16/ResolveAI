# ResolveAI workflows

_Phase 1 package v1.3 · Design for owner review._

[PRD](PRD.md) defines the fictional triage matrix, acceptance IDs and product transitions. This document specifies persistent orchestration.

## Independent state machines

| Entity | Canonical transitions |
| --- | --- |
| Ticket | Submitted → In Progress. In Progress → Awaiting Employee on clarification/confirmation or Awaiting Approval after engineer submission. Matching reply, timeout or failed approval paths return to In Progress. Awaiting Approval continues through execution and verification. Record verification then return to In Progress for staff resolution. Authorized resolution gives Resolved → Closed. WF-01 successful confirmation records both in one transaction. Resolved or Closed → In Progress on reopen with fresh generation. Eligible open tickets → Cancelled with reason and committed-effect review. |
| Run | Active → Waiting for Clarification, Waiting for Confirmation, Waiting for Engineer Review or Waiting for Approval → Active. Terminal states are Completed, Escalated, Failed and Cancelled. Needs Reconciliation is nonterminal and exits through an authorized recorded outcome only. |
| Job | Queued → Running → Succeeded, Failed, Cancelled or Retry Scheduled → Queued. A persisted human wait ends the current job as Succeeded. An expired lease can be claimed with a new fence. |
| Review and approval | Draft → Submitted or Dismissed by engineer, or expires/invalidate before submission. Submitted creates Pending approval. Pending → Approved, Rejected, Expired, Revoked or Invalidated. Approved → Consumed, Expired, Revoked or Invalidated. Terminal approval records are retained. |

A ticket generation fences reassignment, cancellation, closure and reopen. A run may be scheduled by intake or explicit authorized staff start/retry. Failed, denied or exhausted automation hands control to staff. Retrying a terminal run creates a new run after the prior run is fenced. An open case hold blocks mutation for that case, and an open account hold blocks mutation for that account across cases. Reassignment invalidates unused approval and preserves receipt visibility for authorized verification. Resolve or close requires a recorded disposition and no outstanding committed or uncertain effect. Cancellation loses to a committed mutation if execution serialized first. Record the cancellation request, verify or reconcile, then apply the final disposition with history intact.

## Single graph and bounds

- Validate ticket and grants → structured triage → deterministic routing or one clarification wait. Preserve human override. Route plausible but unverified P1/P2 immediately to urgent Manual Triage. Known supported urgent tickets route without waiting for optional diagnostics.
- Investigate using the authorized retrieval and registered read tools below. Record observations and missing data. Branch to cited guidance and confirmation, handoff, or account-unlock draft. No open-ended planning loop.
- Persist each wait and deadline with the run transition and job outcome. Apply the human wait contract below. Employee waits last 24 hours each. Engineer review and approval share the original draft's 30-minute expiry.
- Provisional per run limits are 24 automated node visits, six logical diagnostic reads including verification, six logical LLM decision calls, one logical mutation, and 120 seconds active execution. Each logical provider operation or diagnostic read permits at most two physical attempts on transient failures. Use ten seconds per provider attempt and five seconds per read, or remaining budget if shorter. Retrieval embeddings have their own bounded provider operation under the same time budget and are not LLM decisions. A logical call uses one persistent step key across attempts. A mutation retry after proven rollback uses the original action key and counts as the same logical mutation.
- Charge the persisted active budget for leased execution and automated retry delays, excluding initial/resume dispatch backlog and durable human waits. Use database-clock segment start/deadline records. After crash charge elapsed to lease expiry or deadline, whichever comes first, and never reset counters. Before each call reserve its attempt and clamp to available time. On budget exhaustion, fence late outputs and hand off. Receipt inspection and mandatory verification/reconciliation of an already attempted mutation can continue through a limited recovery path without granting a second logical mutation.

## Scenario branches

| ID | Path and observable checks |
| --- | --- |
| WF-01 | Ask for affected device and error if needed. Read registered gateway and requester-linked synthetic device separately. A healthy gateway and stale profile support guidance only with eligible public runbook evidence. Present distinct observations, source and steps, then wait for confirmation. Success writes Resolved and Closed, with no mutation. Negative confirmation, timeout or missing support hands off to Connectivity with the facts and gaps. |
| WF-02 | Identify application and error. Check eligible evidence, service health and matching incident records. Healthy status and no incident do not identify the root cause. Abstain when no eligible runbook applies. Send known owner Applications, otherwise Manual Triage, with symptom, impact, facts, replies, attempted tools, evidence and gaps, and a concrete next check. Employee gets only a safe escalation update. |
| WF-03 | Directory read verifies locked, eligible exact target/version. Model returns a typed unlock suggestion and rationale referencing permitted evidence. Backend creates immutable draft. Engineer reviews and submits exact version with reason or dismisses it. Distinct scoped approver approves or rejects. Worker revalidates and may commit once. Independent directory read compares current state and version to receipt. Staff resolves and publishes a safe status only after verified disposition. |

## Dispatch contract

Registry keys are `service_health`, `device_vpn_diagnostic`, `incident_lookup`, `directory_account_lookup` and `account_unlock_simulator`. Read targets come from persisted ticket-target relations, never from a model assertion. The dispatch context includes tenant, run, job fence, ticket and generation, purpose, authorized audience and resolved target. Tool handlers validate input and result types against the registry. Separate diagnostics into public-safe and restricted fields. Audit attempts with sanitized results and typed timeouts. Only the approval execution service can invoke the simulator write. There is no public mutation tool endpoint.

## Recovery outcomes

- **Approval unavailable or invalid.** Do not execute. Persist denial, expiry, revocation or invalidation and resume to engineer handoff. A new draft requires a newly authorized run and current evidence.
- **Commit response lost.** Look up the same logical key first. Matching receipt is authoritative for the original commit. Recheck the current state independently and report any later discrepancy separately.
- **Rollback known.** No receipt, durable proof of rollback, matching digest and unchanged permissions, expiry, fence and target allow one same-key retry. A transport or timeout error by itself is not proof.
- **Outcome uncertain.** Once durable storage is available, return the ticket to In Progress and record Needs Reconciliation, an individual case hold, and its link to the account's shared open hold. A scoped reconciler dispositions each case separately. Unknown keeps that case open. Release the account only when all linked cases have conclusive dispositions. Recovery examines receipts and target history without granting mutation authority. [Database](DATABASE.md)

## Human wait contract

Each clarification, confirmation, engineer review and approval wait uses its own UUID bound to tenant, ticket, run, generation and kind, with proposal ID for proposal waits. Exactly one wait may be open per run. Employee wait replies carry `wait_id` on the message endpoint. Ordinary messages omit it. Engineer review, approval decisions and revocation resolve the applicable wait from the proposal on the server.

| Winning transition | Atomic effects and dispatch |
| --- | --- |
| Employee reply or employee wait expiry | Close matching active wait, append its terminal event and enqueue one continuation keyed to that event. Write an accepted reply message in the same commit. |
| Engineer submits exact draft | Close review as submitted and record review and terminal event. Create Pending approval and a new approval wait with the original draft deadline. Set ticket Awaiting Approval and run Waiting for Approval. Enqueue no continuation. |
| Engineer dismisses or review expires | Close review, terminalize draft, append event and enqueue one handoff continuation. Create no approval. |
| Approve, reject, revoke Pending, or approval wait expiry | Close approval wait, record new approval state and terminal event, enqueue one continuation. Only an approved and still eligible result can reach execution. |
| Generation change or cancellation | Close and invalidate old waits and unused approvals with audit. No continuation may revive that generation. Committed effects follow the recovery path. |
| Staff starts or retries automation | Create an authorized fresh run and job from a distinct start event, without a wait ID. |

Take the same locks for command and timeout, then read the database clock. Before deadline the first valid serialized decision wins. At or beyond deadline expiry wins if the wait is still open. A late employee reply can remain history without advancing the run. A late proposal command conflicts. Persist due expiry before responding even when the request returns conflict. Otherwise a timeout sweep closes overdue waits. Enforce one terminal event per wait, one continuation job per eligible terminal event, and command idempotency. Duplicate delivery returns the recorded authorized outcome. A resumed worker rechecks generation, scope and evidence. After approval, expiry or revocation serializes with execution and removes unused authority. The approved continuation already queued observes that state and hands off.

## Recovery authority

Resume from PostgreSQL domain state and the committed-step ledger. Recover the graph projection by folding durable outcomes before invoking the next node. An older checkpoint or pending write cannot undo a wait, budget charge, committed step or receipt. The [Database](DATABASE.md) contract governs fencing and checkpoint persistence. The Phase 2 spike proves this with a harmless foundation step before governed execution is added.

## Phase 3 investigation and clarification

Phase 3 records an intake category when current employee-visible reviewed knowledge identifies a service or supported service family. Intake category remains separate from the later question and guidance decisions. Broad or team impact, a verified P1/P2, and explicit critical outage reports go to human review immediately. An explicit request for human support ends automated investigation.

Each stage reviews the current authorized KB against the original report and all authorized replies. The worker asks one concrete, previously unasked question when a reviewed candidate supplies a missing fact to check. A reply must change the viable candidate set or narrow the missing facts to justify another round. Conflicting facts or approvals, revoked access, a reply that adds no useful fact, an unknown service with no useful follow-up, and an expired wait lead to human review. Staff-only case history remains available through the staff handoff.

The worker records each question in the durable step ledger and opens a separately identified wait. At most one wait can be open per run. The requester can answer publicly. An engineer with current queue access can submit an internal suggestion for the same wait. The first valid response settles the wait and enqueues one fenced continuation. Every subsequent use of a staff suggestion rechecks that engineer's current queue access. Retries recover already committed questions without issuing them again.

There can be at most five clarification waits and one separate confirmation. Intake and the five possible replies can each spend one of six logical knowledge reads. The final read can use a scoped hybrid search to verify the candidate already identified during that read. The subsequent Gemini decision uses synthetic reviewed facts and source text. Existing limits of six logical model decisions, 24 automated visits and 120 active seconds apply, with human waits excluded. This flow attempts at most one logical decision to validate the final procedure. Revocation and applicability are checked again before publication and confirmation. Only explicit positive confirmation with a current eligible citation can resolve the ticket. Negative confirmation and timeouts hand off to scoped support.

This implements the Phase 3 investigation portion of FR-04–09, WF-01/WF-02, AC-05a/b and AC-06a. Phase 4 tools and governed actions remain independent.

For Phase 3 provider validation, send only values that matched the reviewed applicability rules, with their fact types and the risk of the approved employee action. A safe observation can support guidance without proving the cause or fixing the symptom. Provider abstention, missing facts, a category mismatch and a citation mismatch retain separate terminal reasons and still require handoff. An explicit request for human support takes the direct handoff path after the urgent-impact check.

### Opt-in unfamiliar-service diagnostics

`UNFAMILIAR_SERVICE_DIAGNOSTICS_ENABLED=true` enables one additional fact-gathering question after the initial service-identification reply when the current approval check has no named match. The question asks for the displayed error or status and the failure stage. It does not ask for credentials or prescribe a fix. The worker checks current evidence again on the next reply. Urgency, explicit human requests, conflicts and governed procedures retain their existing handoff behavior. The extra question uses the existing clarification and diagnostic-read budgets. The flag defaults to false for the previously evaluated configuration.

### Continuous knowledge lifecycle

Engineer resolutions are recorded separately from requester confirmation. A reopened case is removed from current staff retrieval in the same transaction as reopening. Capture uses only the original description, explicitly public requester clarifications, the engineer outcome and an optional engineer-verified root cause. Case documents are queue-scoped historical evidence, never employee self-help. Automatic case embeddings and Gemini draft generation require `SYNTHETIC_KNOWLEDGE_LEARNING_ENABLED=true` in a known synthetic organization. The provider contract currently does not authorize sending production ticket text. Reviewers should omit confidential details from public article drafts.

Knowledge review is a separate `knowledge.review` grant. Viewing source-derived drafts also requires live access to the source ticket queue. New or changed articles enter a draft review queue, and approval records the reviewer and creates an immutable inactive version. The worker indexes missing chunks and atomically replaces the active version after all embeddings are stored. Withdrawal makes the version ineligible for subsequent searches and existing citation checks. The requester-confirmed case does not authorize publication. The original release record and thresholds continue to apply to their evaluated configuration.

### Intake category and guidance eligibility

The investigation worker records the reported support domain before deciding whether to clarify, provide guidance, or hand off. Current employee-visible service aliases can identify the domain without satisfying a procedure's requirements. Generic domain terms support unfamiliar services, and ambiguous reports remain unclassified. This step runs locally. Gemini continues to evaluate approved procedures and select bounded diagnostic questions under the existing provider policy.

### Hybrid category evidence

For FR-04–09, WF-01/02 and AC-05a/b, AC-06a/b and AC-07c, the worker records the intake category separately from later clarification decisions. A recognized service or distinct reported symptom can take precedence over a conflicting model answer. Evidence strength is qualitative. The category neither selects a procedure nor sets effective priority. The existing Update triage action verifies an engineer category alongside priority and an audited reason.

Synthetic semantic intake can query previously confirmed manual-triage cases in the same organization. The worker checks the most recent engineer triage decision in the resolution cycle and the verifier’s current queue grant. A confirmed resolution alone is insufficient. It uses the symptom index, filters by current version and embedding model, and checks eligibility again after provider work. No historical prose goes to the classifier. The classifier has no authority to publish knowledge. Its structured intent can request the existing handoff. Strong category evidence does not remove the need to recognize an indirect request for a person.
