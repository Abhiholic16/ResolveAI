# ResolveAI API contract

_Phase 1 package v1.3 · Design for owner review._

Design contract for FastAPI under `/api/v1`. See [PRD](PRD.md) for requirements, [Security](SECURITY.md) for scopes and [Workflows](WORKFLOWS.md) for transitions. Names here are proposed public interface names.

## Wire conventions

Use JSON, UUIDs, ISO 8601 UTC timestamps and snake_case enum values, such as `awaiting_employee` and `needs_reconciliation`. Resource responses include ID and row version where mutable. List responses return `items` and nullable opaque `next_cursor`, with a default 25 and maximum 100 items. Cursor binds to scope, order and filters. Ticket order is updated_at descending then UUID descending. Unsupported fields, filters and enums return 422. Include a request ID in responses. Use same-origin session cookies and CSRF controls per [Security](SECURITY.md).

Require `Idempotency-Key` on authenticated POST commands other than session operations. Bind key to actor, tenant, operation and canonical payload including target and transition preconditions. Replay with the same digest returns the original committed operation identity and a freshly authorized projection of its outcome. Key reuse with another digest returns 409. Keys do not bypass current authorization. For ticket transitions require `expected_version`. Proposal commands use `expected_digest` and, for decisions or revocation, `expected_approval_version`. Employee wait replies opt in with `wait_id`. Proposal commands resolve waits server-side by proposal and current generation. Deadline checks use the PostgreSQL clock after acquiring locks. Return 428 for missing required transition preconditions, 401 for unauthenticated, 404 for invisible resources, 403 for visible resources with forbidden actions, 409 for stale/invalid transitions, 429 for throttling and 503 when required durable storage is unavailable. Error body fields are `code`, `message`, `request_id`, and optional sanitized `field_errors`. Never reveal inaccessible evidence or raw service errors.

## Sessions and tickets

Paths relative to the API base. Inputs listed below are the required domain fields unless identified as optional.

| Method and path | Input and success | Access and behavior |
| --- | --- | --- |
| POST /session | login, password → 200 session actor, capabilities and CSRF setup | Seeded identity only. |
| GET /session | → 200 session actor, effective capabilities and CSRF setup | Authenticated. |
| DELETE /session | → 204 | Revoke session and clear cookie. |
| POST /tickets | summary, description, reported_impact, optional device/service hints → 201 ticket with reference and status | Employee. Commit ticket, audit, event, run, job and idempotency record before 201 without a provider call. Return Submitted with reference and row version. Reported impact is separate from initially null verified fields, routing policy version and queue. Hints are untrusted. |
| GET /tickets | status, category, priority, queue, assignment, cursor, limit → 200 list | Own tickets or scoped engineer queues. Explicit Manual Triage backlog grants cover unassigned Submitted tickets. Approver inbox is separate. |
| GET /tickets/{id} | → 200 ticket detail, current allowed actions, active wait where visible | Scope-specific detail DTO. |
| GET /tickets/{id}/messages | cursor, limit → 200 list | Internal messages excluded for employee. Revalidate derived content. |
| POST /tickets/{id}/messages | body, audience, optional wait_id, typed outcome required for a confirmation reply → 201 message | Employee limited to public. Engineer may post internal or public. Without wait_id, post ordinary history. An eligible employee reply with matching wait_id can close the wait once. A visible stale wait reply persists as history with no reply continuation. Unknown or invisible wait IDs return 404. |
| POST /tickets/{id}/triage-override | expected_version, supported classification fields, effective priority, reason → 200 ticket | Scoped engineer, audit and retain override across retries. |
| POST /tickets/{id}/assign | expected_version, queue_id, optional assignee_id, reason → 200 ticket | Source queue grant or explicit unassigned backlog claim grant, plus destination grant. |
| POST /tickets/{id}/transitions | expected_version, action resolve/close/cancel/reopen, reason, outcome required for resolve → 200 ticket or 202 pending disposition | Owning employee or engineer by transition policy. Preserve committed effects. |
| POST /tickets/{id}/runs | expected_version, reason → 202 run ID and initial state | Scoped engineer starts fresh authorized automation when eligible. |
| POST /tickets/{id}/runs/{run_id}/cancel | expected_version, reason → 200 or 202 disposition | Scoped engineer fences active automation and preserves pending verification. |
| GET /tickets/{id}/runs/{run_id} | → 200 state, progress, typed failures and timeline | Authorized staff. |
| POST /tickets/{id}/diagnostics | registered tool key, normalized target selector → 202 job ID | Scoped engineer, read tools only. Server resolves target from persisted relationships. |
| GET /tickets/{id}/handoffs | cursor, limit → 200 scoped context packets | Engineer with ticket visibility. Refilter each evidence reference and diagnostic detail. |
| GET /tickets/{id}/diagnostics | cursor, limit → 200 authorized attempts and sanitized metadata | Scoped staff. |

Ticket detail includes reference, summary, description, status, timestamps and public outcome. Staff may also get queue, assignee, effective triage, run references, receipt references and allowed handoff fields. Message response carries id, author display name, audience, body or unavailable status, eligible citations, and timestamp. Staff drafts sent as public must use server-validated audience provenance. Employee confirmations supply a typed outcome for the matching confirmation wait. The active wait descriptor exposes its UUID, kind and deadline only to eligible actors.

## Review, approvals and reconciliation

| Method and path | Input and success | Access and behavior |
| --- | --- | --- |
| GET /tickets/{id}/proposals | cursor, limit → 200 eligible drafts and reviews | Scoped engineer. |
| POST /proposals/{id}/review | expected_digest, decision submit/dismiss, reason → 200 review and optional approval ID | Engineer reviews unchanged AI draft. Resolve the active review wait by proposal. Submit closes it, creates Pending approval and a new approval wait, and transitions the ticket atomically without enqueueing a continuation. Dismiss closes review and queues handoff once. |
| GET /approvals | state, cursor, limit → 200 scoped inbox | Approver with live grants. |
| GET /approvals/{id} | → 200 exact proposal, review, evidence and approval state | Authorized reviewer or scoped approver with ticket visibility. |
| POST /approvals/{id}/decision | expected_digest, expected_approval_version, decision approve/reject, reason → 200 approval | Distinct scoped human. Resolve the active approval wait by proposal. Accepted decision closes it and enqueues one continuation. Response represents approval state only. |
| POST /approvals/{id}/revoke | expected_digest, expected_approval_version, reason → 200 approval | Current scoped revoke grant, unused authority only. |
| GET /tickets/{id}/receipts/{receipt_id} | → 200 receipt with verified status and optional current discrepancy | Scoped staff. No receipt exposure to employee. |
| POST /tickets/{id}/reconciliation/{hold_id}/disposition | expected_version, result committed/rolled_back/unknown, reason, durable evidence references → 200 hold disposition | Scoped reconciler. Address an individual case hold. Server validates durable evidence and releases the shared account hold only after the last linked case is conclusively reconciled. |

Proposal detail includes target display identity, action, expected target version and state change, rationale, risk, evidence references, digest, review actor and expiry. Receipt includes action key, target, before/after states and versions, actors and commit time. Check evidence eligibility before any detail serialization and suppress stale derived text. There is no endpoint that directly performs account unlock.

## Knowledge and operations

| Method and path | Input and success | Access and behavior |
| --- | --- | --- |
| POST /knowledge/documents | title, owner, scope, synthetic provenance, structured sections → 202 document/version and index job IDs | Knowledge admin. |
| POST /knowledge/documents/{id}/versions | scope, provenance, structured sections → 202 version and index job IDs | Knowledge admin. |
| GET /knowledge/documents/{id}/versions/{version_id} | → 200 eligible metadata and indexing/publication state | Knowledge admin with scope. |
| POST /knowledge/versions/{version_id}/publication | expected_version, action publish/retire/narrow_scope, reason and scope for narrowing → 200 state | Knowledge admin. Publish only indexed versions. |
| GET /tickets/{id}/citations/{citation_id} | → 200 exact title, section, version and authorized content | Recheck ticket, artifact, source eligibility and audience. |
| GET /operations/analytics | from, to, optional queue → 200 scope, range, counts, rates, samples | Authorized aggregates per [Architecture](ARCHITECTURE.md). |
| GET /operations/audit | ticket_id or scoped correlation filter, cursor, limit → 200 event projections | Scoped operational grant, no raw payloads. |
| GET /operations/jobs/{id} | → 200 state, typed failures, attempts, timestamps | Authorized staff or operations grant. |

Indexes, job claims and recovery handling are internal service operations. API contract tests verify status, scope, version checks, duplicates, wait races and filtered response shapes. [Evaluation](EVALUATION.md)

## Initial and transition projections

Expose `reported_impact` independently from nullable `category`, `verified_impact`, `verified_urgency`, `effective_priority`, `routing_policy_version`, `queue_id` and `assignee_id` where authorized. The intake urgent review flag is false. Manual assignment needs a version and destination grant. An unassigned intake claim uses the backlog grant as source authorization. Diagnostics treat the selector as a lookup key for an eligible persisted binding. Requests cannot introduce a binding by supplying a direct target ID.

A matched message returns its history record with an audience-safe indication of whether it advanced the wait. Reject late proposal commands with 409. If a command observes a due active wait, commit the timeout and its continuation first in the same transaction as any late employee history, then return the applicable HTTP outcome. Revoke closes a Pending wait once. Revocation of already Approved authority races execution on the same locks and does not reopen the wait or create a second wait continuation. [Workflows](WORKFLOWS.md)

## Phase 2.2 operational endpoints

These public probes return allowlisted status values and carry `X-Request-ID` and `Cache-Control: no-store`. They use a dedicated probe response shape.

| Method and path | Response | Dependency |
| --- | --- | --- |
| GET /api/v1/health | 200 with `{"status":"ok"}` | Running API process |
| GET /api/v1/ready | 200 with `{"status":"ready"}`, or 503 with `{"status":"unavailable"}` | Reachable PostgreSQL, current Alembic heads and installed vector extension |

## Phase 2.3 session and workspace contract

`POST /api/v1/session` expects `login` and `password`. The local prototype resolves normalized login identifiers in the configured organization. Session POST and GET return `actor` (`id`, `organization_id`, `display_name`, `role`), `grants` (each with `capability`, `queue_id`, `queue_name`), and `csrf_token`. The opaque session ID travels in the cookie. POST requires the exact configured Origin and `X-CSRF-Token: login` as a pre-session custom header. DELETE requires the same Origin and the returned session-bound token in `X-CSRF-Token`. Missing or invalid sessions return 401. Responses are no-store.

Workspace projections are available at `GET /api/v1/workspace/queues`, `GET /api/v1/workspace/queues/{queue_id}`, `GET /api/v1/workspace/approvals`, and `GET /api/v1/workspace/operations`. These expose the eligible queue grants, approval scopes, or operations capability respectively. The first and third return arrays of grants. Direct queue reads return a single grant or 404 and never expose an ungranted queue. Collection access without the requisite role or grant returns 403. These projections contain scope metadata. Ticket, approval decision, jobs, and audit APIs are later work.

## Phase 2.4 ticket implementation

The intake, scoped list and detail, ordinary message, assign, triage override and manual transition routes are active. Ticket details include role-specific allowed actions. The employee projection includes reported impact and the public outcome. Verified triage and routing fields are staff-only. Triage requires a claimed queue and validates the submitted effective priority against the v1.3 matrix. Manual transitions cover Submitted and In Progress cancellation, In Progress resolution, Resolved closure and Resolved or Closed reopen. Wait-linked messages and proposal or tool actions require their later foundation slices.

## Phase 3 direct citation access

`GET /api/v1/tickets/{id}/evidence/{source_id}/{version}/{chunk_id}` reads a current exact evidence chunk. The employee needs ownership of the ticket and employee-visible evidence. An engineer needs access to the ticket's claimed queue and a staff reference published to that same queue. An inaccessible ticket, mismatched citation, superseded version or revoked source returns 404. An unauthenticated request returns 401. Responses use `Cache-Control: no-store`. The endpoint returns the chunk ID, source ID, version, section ID, title, body, policy, kind, category and audience-eligible payload.

## Phase 3 investigation projection

A Phase 3 ticket detail includes `has_investigation: true`. `GET /api/v1/tickets/{id}/investigation` returns the current-generation projection under the existing ticket access rules. Employees see workflow status and, where still eligible, one current cited procedure. Engineers see the handoff reason, operation counts and current historical matches from their ticket queue. Those matches are potential analogues and their observed outcomes belong to the historical cases. The projections are audience-specific and carry the API's no-store policy.

A confirmation is an employee public message with the specific confirmation `wait_id` and an explicit boolean `confirmed`. A clarification message carries the clarification `wait_id` without `confirmed`. Ordinary messages omit both. The matching wait and the existing idempotency rules govern whether a message advances the graph. A negative, late or unsupported confirmation cannot produce an automatic resolution.


## Phase 3 engineer suggestions and investigation handoff

The engineer ticket detail can return `engineer_suggestion_wait` with the ID and deadline of an open Phase 3 clarification. A scoped engineer posts to `/api/v1/tickets/{id}/messages` with the wait ID, an internal audience and verified service, error and applicability facts in the body. The request requires the same CSRF and idempotency protections as a ticket message. Unsupported suggestions are rejected. A distinct request after the wait has settled returns 409. Replaying an accepted request returns its receipt. An internal suggestion and employee clarification contend for the same wait.

The investigation endpoint returns the staff handoff with current citations, observed wait results and an uncalibrated confidence estimate when available. Historical matches are prospective context. Employees receive the public investigation state and currently eligible self-help. A scoped engineer can read a public citation by exact ID when it belongs to the current ticket's investigation and remains available to its requester.

Approved procedures may pin up to four supporting public knowledge sections by exact source, version and section. The worker checks each dependency in the requester's current scope. Gemini must cite the full approved set and the employee and engineer projections expose the verified references. Revoking any dependency withholds guidance and blocks automated confirmation-based resolution.
