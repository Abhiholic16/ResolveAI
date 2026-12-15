# ResolveAI security design

_Phase 1 package v1.3 · Design for owner review._

Scope is the simulated prototype. Controls implement [PRD NFR-01–05](PRD.md) and the [workflow lifecycle](WORKFLOWS.md).

## Identity and access

Use seeded synthetic users, salted password hashes, short-lived opaque server-side sessions and secure HttpOnly SameSite cookies on hosted access. Persist token hashes only. Rotate on login, support logout revocation, require CSRF tokens and same-origin validation for unsafe methods, rate-limit login, and invalidate or reauthorize existing sessions on grant changes. Never trust a role, queue, user ID or scope asserted by the browser, model, checkpoint or job payload. Separate app, migration and backup privileges. Restrict ingress to the same-origin frontend and egress to the configured provider when enabled.

| Principal | Authoritative grants |
| --- | --- |
| Employee | Own tickets and public projections only. May respond to active waits and reopen or cancel own eligible ticket. |
| Engineer | Current ticket or queue grant; explicit transfer destination and diagnostic tool/target scope where applicable. Unlock review requires Identity investigation scope on the exact target. |
| Approver | Current ticket visibility plus independent unlock scope for that target. Cannot be the reviewing engineer and cannot alter proposal contents. |
| Admin | Configuration and knowledge grants and permitted audit/aggregate scopes. An independent grant is needed for ticket content, diagnostics or approval action. Revoking unused approval requires explicit scoped revoke authority. |
| Workflow service | Narrow runtime principal bound to run, ticket, generation, step and current user/resource scopes. No human approval or discretionary tool policy. |
| Reconciler | Explicit case and account scope. Can inspect receipts and disposition an existing hold. |

Apply scoped queries before pagination and filter every serialized DTO and export surface. Apply 401 to anonymous requests, 404 to invisible resources, 403 to forbidden actions on visible resources and 409 to stale allowed transitions. Check grants on dispatch, resume, approval and under lock at execution. Clear client caches on identity change or downgrade and revalidate visible views when authorization changes. Sensitive API responses use private, no-store caching. Do not retain them in browser storage.

## Evidence and injection controls

1. Intersect publication state, exact version and section, actor, ticket scope and output audience before ranking. ACLs remain effective if vectors remain indexed.
2. Treat all untrusted text as delimited data, including tool results. Validate model schema, allowlisted values, resource bindings and policy rules independently. Disable provider-side tools. The model cannot choose arbitrary commands, URLs or identities. A low-confidence, malformed or unsupported outcome falls back to clarification or human review.
3. Separate employee prompts from internal prompts. Employee generation uses public messages, audience-eligible evidence and approved public diagnostic fields. Never paraphrase staff-only notes or use internal source titles or identifiers as context.
4. Persist exact dependencies for answers, summaries, drafts, citations and derivative artifacts. Revalidate on cache hit, resume, approval view, history render, citation click and final emission. Use a consistent authorization read for projection and withhold output if policy changed before release. Suppress entire affected artifacts, including derived text, previews and citations, until regenerated using eligible sources. Already delivered content cannot be recalled. Best-effort cleanup of caches and vectors is secondary to authoritative read enforcement.
5. Restrict audit views to eligible events and approved fields. Redact access tokens, provider keys, raw prompts/passages, internal notes and synthetic secret sentinels from logs and traces. Record IDs and typed outcomes, not provider error bodies. Report unauthorized disclosure as a release-blocking violation.

## Mutation safeguards

Persist the AI draft, engineer submission and approval as separately attributable facts. Bind approval to proposal identity, normalized action digest, target version, evidence and 30-minute expiry. Validate exact match and distinct human identity in the approval transaction. Recheck current scopes, evidence, hold, ticket generation and worker fence at execution. Serialize revocation and cancellation with mutation. Use the unique action key and atomic account update, approval consumption, receipt and audit contract in [Database](DATABASE.md). Return a replay only to currently authorized staff. Never treat an approval state as proof of an effect. Verification and unknown-outcome handling follow [Workflows](WORKFLOWS.md).

## Operating controls and review

Restrict database/backups by role and encrypt hosted transport and backups. Keep secrets outside source control and provider calls synthetic. Rate-limit and bound input lengths, query results, job attempts and provider spend. Sanitize rendered Markdown and disallow unsafe links/embedded HTML. Track retention durations and reset authority before release. Reset only isolated fixture stores with the worker drained or stopped and verify the instance identity. Audit changes to grants and configuration. Test missing and cross-role scope, direct citation access, revoked warm caches, injected text, approval races and receipt replay under AC-03 through AC-07. [Evaluation](EVALUATION.md)

## Intake scope and execution isolation

Employee reports and target hints carry no authorization. Explicit backlog grants scope unassigned Submitted tickets. Validate persisted device ownership, registered service relationship or scoped Identity account binding on the server and revalidate before dispatch. Deny cross-tenant and equivalent out-of-scope direct IDs just as for list access.

Enforce human wait identity, current generation, database deadline and exact proposal digest in the transition transaction. Resolve proposal waits server-side. Dismissed and expired review drafts cannot acquire approval. Revocation of unused authority and execution serialize under the same locks.

Use the approval execution service as the sole runtime account writer. Seed and fault setup run under separate test-only credentials on isolated synthetic databases, with no runtime endpoint or deployed privilege for fixture writes. Block execution for a case hold or any open account hold. Conclusive reconciliation applies to the individual case and releases the account only after all linked cases are clear. Treat receipts as immutable proof of prior commit even when current account state differs. Reconciliation has no write authority over account state.

Apply current authorization and evidence eligibility after recovery. A valid checkout of a checkpoint or pending write confers no grants. Enforce the database fence on all worker persistence paths. [Database](DATABASE.md)

## Phase 2.3 identity controls

Argon2id verifies individually salted password hashes. Login rotates the presented session, and logout revokes it server-side. Sessions expire after eight hours. The cookie uses HttpOnly and SameSite=Lax, with Secure for HTTPS origins. Loopback HTTP requires explicit local configuration. Unsafe requests require an exact configured Origin. Before login the browser must send a custom header and the API allows no cross-origin requests. After login the CSRF token is derived from the session secret and checked independently of the Origin.

The shared PostgreSQL throttle permits five attempts per normalized login in five minutes and 60 attempts per instance per minute. A bounded per-process hashing pool protects memory when attempts arrive concurrently. The server projects only live grants from the session's organization. The workspace UI refreshes the session periodically and on focus, clears cached workspace queries when identity or grants change, and gates routes separately from the API. Operational readiness retains the Phase 2.2 public contract. Hosted provisioning, privilege separation, durable security audit, and retention remain release work.

## Phase 3 approved decisions

Recheck eligibility at retrieval, before generation and publication, and on every artifact or direct citation read. Use exact source, version and chunk references. Engineer-only evidence stays out of employee generation and delivery. Retrieved content is untrusted data. Send only eligible synthetic material to the provider and keep credentials and sensitive content out of requests and telemetry.

## Phase 3 investigation boundary

The worker evaluates reported facts locally before making provider requests. It sends only reviewed public terms and a currently authorized employee procedure. Free-form employee reports and internal engineer suggestions remain in PostgreSQL. Retrieved prose is data. The model's rationale and missing-fact text are never used as guidance. Worker publication and confirmation serialize with document policy updates under the organization lock and revalidate the exact cited dependency. Every artifact and citation read checks current scope independently. The original contract for separate engineer evidence continues to apply.

### Synthetic semantic intake

The worker's synthetic semantic intake flag defaults to off. Enable it only in an isolated deployment using fictional reports. The worker also checks the seeded `resolveai-demo` organization, skips local urgent or explicit human requests, and screens for common secrets and prompt-injection markers before transmitting a report. Those screens do not establish that a report is safe to transmit in production.

Gemini returns only a category and handling intent. An intake result cannot authorize access, publish guidance, or resolve a ticket. A human intent can only trigger the existing authorized handover. Provider failure retains the local classification and existing evidence and escalation checks. The worker reserves at most one semantic intake decision per workflow, counts it against the existing provider budget, and caps the call deadline at 10.5 seconds.

## Phase 3 engineer suggestion controls

A suggestion uses the scoped ticket write path with CSRF, idempotency, current queue membership and a matching clarification wait. The worker rechecks the suggestion author's active role and queue grant when reserving the continuation. Only the canonical reviewed fictional input can reach Gemini. Internal notes and raw model rationale stay out of employee responses. The staff investigation view rereads current citations and restricts historical matches to the engineer's current ticket queue.
