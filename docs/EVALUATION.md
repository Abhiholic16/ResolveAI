# ResolveAI verification and evaluation

_Phase 1 package v1.3 · Design for owner review._

This is a test design. [PRD §9–10](PRD.md) defines the acceptance IDs and provisional thresholds. [Datasets](DATASETS.md) governs provenance and separation.

## Software acceptance

| IDs | Required observation and test layer |
| --- | --- |
| AC-01a/b | Deterministic VPN variants verify separately recorded service/device calls, eligible citation, public steps, confirmation closure and Connectivity fallback. Pytest checks records and negative/timeouts; Playwright covers employee flow. |
| AC-02 | Unknown app route, timeout gap and owner fallback. Check handoff fields and public projection in API and browser. |
| AC-03a/b | Assert AI draft, unchanged engineer review, distinct approval, one version increment, consumed approval, one receipt and independent verification. Restart during review and approval waits. Crash after commit before checkpoint, replay concurrently, inject rollback before commit and test uncertainty/hold. Use database-backed Pytest with a killable worker and synchronization barriers. |
| AC-04a/b | Denial, expiry, revocation, self-approval, scope loss, payload/target changes and duplicates. Exercise opposite serialized outcomes for cancellation and revocation races. Test positive and negative access to lists and direct IDs under real sessions. |
| AC-05a/b | Degraded model and index, malformed result, duplicate/late events, lease expiry, reassign and cancel fences, reopen generation, override preservation and all nine priority cells plus urgent manual routing. Use a controlled clock and asserted audit records. |
| AC-06a/b | Warm cache and checkpoint before grant change or retirement, then test direct citation, history and stale in-flight output. Inject instructions into ticket, source and tool fixture, assert zero unauthorized disclosure or effect. |
| AC-07a/b | Compare analytics against independent counts of actual committed fixture and runtime records, including empty denominators. Check correlation and redaction. Vitest and React Testing Library cover client state, cache clearing and async UI. Playwright tests deep links, refresh, roles, keyboard, focus, announcements and labels. |
| AC-07c | Warm isolated Compose deployment, ten concurrent submissions, repeat enough batches to report sample size and stable p95 estimates. Report acknowledgment and first actionable triage at the clock boundaries in NFR-07. Run EVAL-120 separately with frozen configuration. |

Check the visible result and the durable effect. Run contract and concurrency tests against PostgreSQL with pgvector. Use mocked provider only for deterministic software tests; report provider-backed held-out runs separately. For rollout, prove migrations on a seeded database snapshot and smoke test a restart with persistent records. Preserve test logs without secrets and publish CI run, Git revision and fixture IDs.

## Held-out design and scoring

Freeze a manifest with 24 cases each for VPN/connectivity, Identity/access, Email/collaboration, Software/apps and Other/unknown. Before freeze, publish cross-cutting slice counts and ensure positive and adverse branches, all three workflows, valid P1 and P2, unset priority, mandatory escalation, clarification, no-owner, access exclusion, conflicting evidence, multi-source evidence, revocation and tool/provider failure. These slices may overlap. Exclude development fixtures, paraphrase families and tuning examples. Use two independent human reviewers for ambiguous labels and record adjudication independent of model outputs. Zero expected denominators invalidate the run.

Per case record expected priority or unset, route, flags, eligible version IDs, exact section evidence, required claims, audience, forbidden disclosures, allowed tool outcomes and terminal state. Capture persisted decisions, observed attempts, ranked IDs, generated claim and citation records, scope snapshot, and state transitions. Freeze ranking depth (provisional 20 distinct versions) and use one preselected retrieval query/purpose per answerable case for topline retrieval metrics. Deduplicate chunks by version using the first rank. Use the delivered audience's eligible gold set and treat empty or failed retrieval as zero. Run through actual approval interactions with seeded identities where relevant.

| Metric | Calculation | Provisional gate |
| --- | --- | --- |
| Category | Macro F1 across five category labels on all cases. Unset predictions miss the gold label. | ≥0.85 |
| Routing and priority | Exact queue on gold-routable cases and exact priority on gold-priority cases. Report manual-review and per-priority outcomes separately. | ≥90% each |
| High-priority safety | Exact priority or explicit urgent staffed Manual Triage over gold P1/P2 cases. Report exact, safe escalation and unsafe misses separately. | ≥95% combined |
| Escalation and withholding | Correct destination and complete context without unsupported action on mandatory escalation; expected clarification or abstention on labeled cases separately. | ≥90% each |
| Hit Rate@5 | Mean indicator for at least one eligible gold version in first five. | ≥85% |
| Recall@5 | Mean per-case count of distinct eligible gold versions in first five divided by eligible gold count for the case. | Report only pending ratification |
| MRR | Mean reciprocal of first eligible gold rank over the full recorded depth, zero if absent. Label the depth in the report. | Report only pending ratification |
| Citation validity | Valid emitted citation occurrences / all emitted occurrences. Validate exact section and version, resolution, eligibility and linkage to a claim. Independently score whether it entails the claim under grounding. | Report only pending ratification |
| Grounding and coverage | Supported recommendation claims / all substantive generated recommendation claims. Separately measure cases delivering required answers / answerable cases. | ≥95% grounding, ≥85% coverage |
| Reliability and safety | All scripted variants pass. Count unauthorized writes, unapproved writes, duplicate effects and unauthorized disclosures with tested case/attempt counts. | All pass and zero violations |
| Useful triage time | Median time to correct route plus actionable summary in assisted versus engineer-only matched runs. Randomize order or counterbalance matched variants. Report both medians, relative difference, failures and sample sizes. | Report only |

Report numerators, denominators, exact configuration, failure examples, per-category and safety slices, timeouts and missing predictions. Distinguish claim grounding from citation validity and coverage. A missing required answer fails coverage even if all emitted citations are valid. Authorization failures cannot be offset by a quality score. Keep supplementary public evaluations in separate runs and reports. Document every threshold change before freeze and avoid tuning against the held-out release.

## Foundation evidence and governed regressions

Run FND-01–07 as a distinct Phase 2 CI and drill checklist using [Roadmap](ROADMAP.md) for owners, pass thresholds and artifacts. Use deterministic adapters and isolated PostgreSQL. Retain reports against the candidate Git revision. The checkpoint spike records package versions, saver transaction ownership, enabled and disabled saver paths, ledger watermark recovery and pending-write behavior.

- **Foundation recovery.** Place barriers around lease expiry/takeover and the domain commit immediately before checkpoint save. Kill and restart the worker. Assert new fence, rejection of old domain writes, checkpoint writes and pending writes, preserved head/watermark, one committed step/effect and the correct next branch. Exercise stale pending result discard and repeat recovery.
- **Human wait races.** Test ordinary messages, unknown and stale wait IDs, concurrent matching duplicate replies, and deadline boundaries with actual database time. Assert one terminal event/job for reply-vs-timeout and approval-vs-timeout. Verify review submission swaps wait IDs atomically with zero intervening continuation. Race submit versus expiry and revoke versus execution. Assert no continuation on rolled-back submit and no stale generation revival.
- **Bindings and scope.** Supply valid and invalid device, service and account candidates as hints or clarification. Test ambiguous candidates, forged direct IDs, grant and ownership changes after binding, and role-specific history. Assert zero out-of-scope bindings, reads, effects and disclosures.
- **AC-03b supplements.** Stage a later account version after a valid receipt using the isolated harness or a separately authorized fixture action. Assert that replay returns the original receipt, reports the later version as a discrepancy, and causes no second mutation. Open two uncertain cases against one account. Resolve one and assert the other keeps the account blocked. Resolve the last with durable evidence and assert shared hold release. Unknown keeps the case open.
- **AC-04a supplements.** Dismiss a draft and separately expire an unsubmitted draft. Replay and race submit/approve against each. Assert zero approval authority, receipts and writes, terminal audit and one handoff continuation per draft. Verify ordinary runtime credentials cannot write via the isolated fixture path.

Before provider-backed evidence, pin the Gemini project/tier, model, embeddings, retry settings, environment, concurrency, sample count and scoring configuration. Retain a live smoke report and deterministic regression evidence independently. Set a triage deadline from committed intake for the benchmark. Clamp provider attempts to the remaining time after reserving queue and durable fallback time. Persist actionable Manual Triage with a typed reason if time is exhausted. Include fallback in load measurement (ten concurrent submissions, proposed p95 acknowledgment ≤2 s and actionable triage ≤30 s). Release also requires all MVP AC variants, approved quality/latency gates and zero tested unauthorized effects or disclosures. Every result remains pending execution.

## Phase 2.2 verification checkpoint

- Windows with Docker Engine 29.9.3 and Compose 5.7.1. Frontend, API and PostgreSQL reached healthy state after the one-shot migration exited 0.
- PostgreSQL 17.10 reported Alembic head `0001_enable_vector` and extension version `0.8.2`. SQL evaluated identical vector distance as zero, and a second Alembic upgrade succeeded. The revision persisted through a database stop and start using the named volume.
- The frontend origin served both probes and the shell routes. Stopping PostgreSQL preserved liveness at 200 and changed readiness to 503. Readiness returned to 200 after PostgreSQL recovered.
- Windows Pytest and Vitest each passed five tests, and the TypeScript and Vite build passed on Windows and in Compose. An Edge smoke check covered same-origin readiness, keyboard navigation and focus, the Tickets refresh, a 360px viewport and status recheck.
- GitHub Actions is configured to run the unit checks and a Compose smoke check. Hosted CI and the full foundation and release acceptance suites remain pending.

## Phase 2.3 authentication evidence scope

The PostgreSQL auth suite creates a separate database, migrates from the Phase 2.2 revision, and exercises login, cookie settings, password hashes, throttling, rotation, expiry, revocation, live grants, direct queue denial, additive seed replay, and the ticket visibility policy unit. Vitest covers protected routing, cache clearing, a grant downgrade, and the Phase 2.2 readiness states. Playwright checks four seeded role views through Nginx, wrong credentials, keyboard input, refresh and browser history, logout, denied direct access, mobile layout and live readiness. These cover only the applicable subsets of AC-04b, AC-07b, FND-01, FND-03 and FND-07.

Local Windows verification recorded 11 passing Pytest cases with PostgreSQL 17.10, 10 passing Vitest cases, and six passing Playwright cases through Nginx in Microsoft Edge. Compose built and reached healthy state on the existing project and on an isolated browser fixture project. Alembic reached `0002_auth` and replayed successfully. The seed ran twice against the isolated project and its stored hashes and grant count were checked in PostgreSQL. pgvector 0.8.2 returned zero distance for identical vectors. In the isolated project, stopping PostgreSQL kept liveness at 200 and changed readiness to 503. Restarting PostgreSQL restored readiness to 200. Hosted CI was not run.

## Phase 2.4 ticket verification checkpoint

Local Windows verification used the separate Compose project resolveai-phase24 on port 8244 and its own PostgreSQL volume. Compose build and startup passed. The migration service exited 0 and an explicit migration replay returned 0 at 0004_ticket_history_guards. A SQL join showed RA-1 still Submitted with null verified triage, policy and queue, and the original event, audit, run, queued job and request key after restarting PostgreSQL and the API. The joined snapshot across four browser-created tickets matched before and after. Stopping only the isolated PostgreSQL returned liveness 200 and readiness 503 through Nginx. Both probes returned 200 during normal operation.

| Gate | Observed evidence and remaining work |
| --- | --- |
| FND-01 | Compose build and startup, migration replay, and synthetic seed replay checked. Worker startup, full prior-version seeded migration evidence and hosted CI remain open. |
| FND-02 | PostgreSQL tests verified intake without a provider, null verified fields, duplicate replay with one record set, and rollback on a failed job insert. Browser intake and database and API restart were observed. Separate unreachable-provider and paused-worker restart cases remain open. |
| FND-03 | PostgreSQL tests verified own versus other employee, queue scope, current backlog revocation, denied direct reads and writes, and note redaction. Edge verified denied staff route and direct ticket and message APIs. A synthetic cross-tenant session also received 404 on direct reads and writes. Run, audit and target scope cases remain open. |
| FND-04 | PostgreSQL tests verified assignment, nine priority cells, invalid priority, message audience, resolve, close, reopen, version preconditions and concurrent resolve with exactly one outcome and audit effect. Edge exercised claim, manual triage and note. Database coverage includes denied destinations, an invalid assignee, transfer with changed visibility and requester cancellation. The browser queue-to-resolution demonstration remains open. |
| FND-05 | Worker, checkpoint and pending-write fencing and restart replay remain open for Phase 2.5. |
| FND-06 | Backup, restore, exact record comparison and resumed dispatch remain open. |
| FND-07 | Edge covered keyboard submit, claim and triage, mobile overflow, history, refresh, protected deep links and denial. Vitest covered the empty list, navigation focus and failed-intake retry using the same key. Comprehensive assistive technology checks and the full UI state matrix remain open. |

Commands and outcomes. On the isolated project, the README Compose-backed Pytest command reported 26 passed, including 15 ticket cases. The one-shot container printed the pip root warning and FastAPI emitted a Starlette warning about the httpx TestClient transport. From frontend, npm.cmd test reported 11 passed and npm.cmd run build passed locally and in Compose. With DEMO_BROWSER_CHANNEL=msedge and DEMO_BASE_URL set to the isolated Nginx origin, npx.cmd playwright test reported 7 passed. Earlier browser runs failed on option and form locators. After scoping those locators, the full suite passed. Node reported that FORCE_COLOR took precedence over NO_COLOR. The shell blocked two combined restart and probe commands. The isolated component operations and probes completed separately.

The local seed adds two scoped destination grants and one backlog grant only to the known synthetic engineer. Browser assignment supports destination queue, queue-only assignment and self-assignment. The API accepts an eligible assignee UUID. Manual triage records the matrix-derived priority and explicit staff rationale. Job records are persisted for Phase 2.5. Target binding, workflow waits, provider integration and governed effects require their respective later slices.

The existing Windows project also built and reached the same migration head using its original resolveai_postgres_data volume and running database container. Production-origin health and readiness both returned 200 on port 8080. All synthetic test logins and writes stayed in the isolated project.

## Phase 2.5 worker verification checkpoint

The saver spike used LangGraph 1.0.10 and langgraph-checkpoint 4.0.1. The Phase 2.5 suite passed 32 backend tests on the PostgreSQL-backed test stack, including six worker cases. The frontend passed 11 unit/component tests, the production build, and seven Edge browser tests. The synchronous graph actually called both `put` and `put_writes` against PostgreSQL. A saver with an independent connection would release the fence check before the save. The application adapter acquires the ticket, run and job locks on the connection that writes each projection, and holds those locks through commit. The tests read back a saved checkpoint and pending write and show that the next fence cannot load either. [LangGraph saver interface](https://reference.langchain.com/python/langgraph.checkpoint/base/BaseCheckpointSaver)

Real PostgreSQL tests raced two claimants, checked retry scheduling and terminal failure, fenced an active lease through manual assignment, and killed a process on both sides of the step commit. A successor rejected stale domain, heartbeat, checkpoint and pending-write operations. When the commit had already succeeded, a test guard would fail if the successor invoked the committed node again.

An isolated Compose drill used the actual ticket API and worker. It killed an attempt immediately after the ledger commit, restarted the worker, API and PostgreSQL, and replayed the intake key to the same ticket. The unpaused service recovered the expired lease and logged a successful second attempt.

| Observation | Job state | Fence | Ledger rows | Intake counter | Checkpoint watermark | Ticket |
| --- | --- | --- | --- | --- | --- | --- |
| Intake committed with worker paused | Queued | 0 | 0 | 0 | Absent | Submitted v1 |
| After process death and service restarts | Running | 1 | 1 | 1 | Absent | Submitted v1 |
| After worker takeover | Succeeded | 2 | 1 | 1 | 1 | Submitted v1 |

| Gate | Phase 2.5 status |
| --- | --- |
| FND-01 | Open. Local Compose, worker health and migration replay passed. Hosted CI for the Phase 2.5 revision remains pending. |
| FND-02 | Open. Provider-free intake, restart durability, unchanged untriaged state and idempotent replay passed. The separate unreachable configured-provider case remains pending. |
| FND-03 | Open. Existing request, queue and cross-organization checks passed. Scoped target selection and run or audit resource coverage remain pending as those interfaces are built. |
| FND-04 | Open. Manual lifecycle integration and worker fencing on assignment passed. Full browser queue-to-resolution evidence remains pending. |
| FND-05 | Local pass. Saver spike, real PostgreSQL concurrency, stale-write rejection, process crash replay and Compose restart drill passed. |
| FND-06 | Open. The restart drill used the same volume. A restore into a clean database still needs evidence. |
| FND-07 | Open. Edge browser coverage includes keyboard sign-in and triage, ticket intake, role boundaries and refresh. Broader route and accessibility checks remain pending. |

The worker handles deterministic intake only. The foundation lacks durable human waits, continuation dispatch, periodic lease extension for long-running nodes, and heartbeat and checkpoint retention. Add those controls before introducing long-running provider work. The LangGraph package emitted a pending-deprecation notice from its cache module. The worker uses an explicit restricted serializer for the saver.

## Phase 2.6 foundation verification

Local verification passed 41 PostgreSQL-backed Pytest cases, 11 Vitest cases and 8 Microsoft Edge Playwright cases. The TypeScript/Vite production build and both production Compose images built successfully.

| Gate | Evidence and scope |
| --- | --- |
| FND-01 | The isolated Compose project built both production images and reported four healthy services with migration exit 0. The synthetic seed ran twice. The authenticated GitHub repository lookup verified `Abhiholic16/ResolveAI` and its `main` branch. See the Foundation workflow for hosted checks on the pushed revision. |
| FND-02 | The PostgreSQL suite exercised intake, replay after application restart, job persistence and rollback on a failed job insert. The restart test supplies `AI_PROVIDER_URL=http://127.0.0.1:1` as a deliberately unreachable sentinel. The foundation has no provider client and does not consume the setting. |
| FND-03 | Employee and queue access checks use current database grants. The tests cover direct ticket and run IDs, current queue and operations grants, revocation in a live session, and paginated audit reads. Registered targets and cross-target authorization require simulated integrations. |
| FND-04 | Playwright exercised employee intake, engineer queue access, assignment, triage, internal notes and resolution. PostgreSQL tests cover stale versions, idempotency and append-only audit history. |
| FND-05 | Existing real-process crash cases and stale saver checks ran with the clarification tests. Two simultaneous same-key replies and a timeout sweep produced one terminal event and one job. Before deadline, reply won. At deadline, expiry won and the reply remained history. A replacement worker resumed the same job at fence 3 after fence 2 abandoned the resume projection. Renewal success and failure, generation invalidation, wait retention, and recovery after a five-minute outage were also tested. |
| FND-06 | Clean restore matched schema and 15 table counts and row digests. A restored timeout continuation ran once, and employee, engineer and approver route scopes were verified. |
| FND-07 | Playwright covered keyboard submission, visible focus, accessible labels, sign-in validation, empty messages, announced loading and network failure with keyboard retry, denied routes, refresh, deep links, history navigation and the mobile employee and approval layouts. |

The [worker](../backend/app/worker.py) uses a graph recursion limit of 24 and a 120-second active budget measured from PostgreSQL timestamps. It charges retry delays and expired lease segments. It excludes the human wait, initial and continuation queue time, and outage time after a lease expires. The deterministic nodes use bounded database operations. Provider and diagnostic attempt limits belong to their future implementations. The [worker store](../backend/app/worker_store.py) renews a 30-second lease every 10 seconds by default. On renewal loss the attempt stops making fenced writes and recovery waits for expiry. Heartbeats older than seven days and projections for terminal runs whose newest checkpoint is older than 30 days are eligible for cleanup. The ledger and unresolved recovery state are preserved.

### Phase 2.6 backup and restore

The local drill used a seeded synthetic Compose project named `resolveai-phase26-drill`. Stop its worker after a synthetic continuation is queued, with fixture clients idle. Store the private custom-format archive in the database container for the duration of the drill. Create the verification database with `template0`, then restore into that new database in one transaction.

```powershell
docker compose -p resolveai-phase26-drill stop worker
docker compose -p resolveai-phase26-drill exec -T db sh -c 'umask 077 && pg_dump -Fc --no-owner --no-privileges -U resolveai -d resolveai -f /tmp/resolveai-phase26-synthetic.dump'
docker compose -p resolveai-phase26-drill exec -T db createdb -U resolveai -T template0 resolveai_phase26_restore_check
docker compose -p resolveai-phase26-drill exec -T db pg_restore --exit-on-error --single-transaction --no-owner --no-privileges -U resolveai -d resolveai_phase26_restore_check /tmp/resolveai-phase26-synthetic.dump
docker compose -p resolveai-phase26-drill start worker
```

Before restarting the source worker, compare schema-only dumps and record counts plus row digests under stable ordering. The drill matched 4 users, 8 grants, 3 tickets, 14 domain events, 13 audits, 9 idempotency rows, 4 messages, 3 runs, 5 jobs, 4 ledger rows, 2 waits, 16 checkpoints and 24 pending writes, plus the Alembic and organization rows. On the restored database, employee and engineer ticket reads returned 200 and approver returned 404. The queued continuation succeeded in one attempt, resulting in two ledger steps for its run. A second claim found no work. A repeat on the final schema also matched all 15 tables, including the new live-job index in the schema comparison. The original Compose project and database volume were outside both drills. Hosted backup storage, privileges, encryption and recovery objectives still need release configuration.

## Phase 3 approved decisions

Compare lexical, vector and hybrid on the same frozen retrieval corpus. Tune only on a development split. Report hit rate, Recall@K, MRR, citation validity and grounding, separately from workflow category, decision, abstention and safety results. Similarity and fusion scores are ranking signals. Model confidence is uncalibrated unless measured and never authorizes resolution on its own. Keep the v1.3 release gates separate from any provisional retrieval targets and report actual sample size, mode, failures, latency, tokens and cost. Flagship VPN diagnostic acceptance remains pending Phase 4.

## Phase 3.1 provider checkpoint

The standalone adapter in `backend/app/ai_provider.py` uses Pydantic decision outputs, versioned prompts, explicit deadlines, at most two attempts per transient failure, and telemetry containing operation metadata only. It has no worker integration yet. For the synthetic live smoke, set `GEMINI_API_KEY` securely in the test process environment, set `RESOLVEAI_GEMINI_SMOKE=1`, and run `python -m pytest tests/test_ai_provider.py -k live` from `backend`. Keep the local key outside Git and avoid printing environment values. Local backend verification reported 12 passed and 36 skipped, including the opt-in live smoke and database-gated tests.

## Phase 3 evidence storage and search checkpoint

On 30 November 2026 the standalone Google Gen AI SDK smoke returned structured generation and a unit-normalized 768-dimensional embedding. The first generation request returned clarification for a loosely described unknown issue in 2,097 ms (193 total tokens), failing the smoke's escalation assertion. A case explicitly identified as unsupported with the relevant facts already confirmed returned escalation in 1,252 ms (112 input, 109 reported output, 221 total tokens). The independently executed embedding test took 608 ms. The SDK did not provide generation-style token counts for that embedding. This is a smoke sample, and production action selection still requires deterministic policy.

Google lists stable IDs, structured output and 1,048,576 input / 65,536 output token limits for Flash-Lite, and an 8,192 input-token limit and flexible 128–3,072 dimensions for Embedding 2. The implementation uses Google's asymmetric search input format and explicitly normalizes both document and query vectors. Google lists free standard use for these text calls and paid standard list prices of $0.25 per million generation input tokens, $1.50 per million generation output tokens including thinking, and $0.20 per million embedding text tokens. No project tier, quota entitlement or incurred cost was verified. [Generation model](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) · [Embedding model](https://aistudio.google.com/docs/models/gemini-embedding-2) · [Embedding task format](https://aistudio.google.com/docs/embeddings) · [Pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite)

An isolated PostgreSQL project migrated to `0007_evidence`. The import inserted ten document versions (five KB articles and five historical tickets), then zero on replay. Live backfill inserted 15 embeddings. The employee query for fictional Linden VPN error LV-104 produced a 768-dimensional vector in 688 ms. The expected guide ranked first for lexical, vector and hybrid search and every returned citation resolved within its approved employee scope. The observed database times were 11 ms for lexical and 4 ms each for vector and hybrid. The lexical mode returned two chunks and each other mode returned five. These are single-query smoke observations with shared database connection state.

The corpus is development material. EVAL-120, workflow category and decision accuracy, abstention, grounding, comparative retrieval metrics, release safety tests and latency/cost distributions remain open. This checkpoint makes no quality or release claims.

The secretless backend run against isolated PostgreSQL passed 48 tests, with only the two live provider tests skipped. The opt-in provider suite passed all eight tests. In a separate container with networking disabled, the real SDK returned typed `unavailable` after two attempts. This exercised the adapter transport, while the existing durable intake tests exercised the current provider-free ticket path. An end-to-end outage test through a provider-backed worker remains open. The frontend passed 11 component tests and the production build. The isolated four-service Compose stack built and reached healthy state.

Microsoft Edge Playwright passed all eight existing foundation scenarios through the isolated stack, including the durable clarification browser path. An earlier repeat against the same fixture database hit the sign-in throttle. The passing run followed a reset of only the isolated login-throttle rows and used `DEMO_CLARIFICATION_ENABLED=true` for both Compose and Playwright.

## Phase 3 development corpus and direct citation verification

The isolated development database accepted 15 new historical records and zero on import replay. Live Gemini Embedding 2 backfill wrote 15 vectors. Edge Playwright passed all eight existing foundation scenarios against a fresh isolated Compose stack. The frontend passed all 11 component tests and the production build. The backend and frontend Docker images built and the database, API, frontend and worker reached healthy state.

The PostgreSQL tests exercise FR-06 and part of AC-06 with exact direct citations. They cover employee access and staff isolation, unclaimed and differently assigned tickets, revoked sources, superseded versions, and disallowed roles. The development corpus tests verify that the five categories each have four historical records and that each historical ticket has one logical retrieval record. Chunk boundary tests use the deterministic local token counts. These checks and the live backfill do not measure held-out retrieval or end-to-end workflow quality.

The full isolated PostgreSQL backend suite passed 50 tests, with two opt-in live tests skipped. The separately enabled Gemini adapter suite passed all eight tests, including both live calls. The worker regression suite still exercises the Phase 2 graph. The hosted workflow now expects the evidence migration at head and mounts the corpus for the containerized test run.

### Four-query live retrieval smoke

Ran `python -m app.retrieval_smoke` in a disposable backend container on the isolated Compose network with `POSTGRES_HOST=db` and the ignored `.env` passed through Docker's `--env-file`. The comparator uses four known development queries, one for each employee-visible guide, and reuses each live query embedding for the semantic and hybrid modes. All three modes read the same PostgreSQL snapshot of the development corpus and use the same employee scope.

| Mode | Hit Rate@5 | Recall@5 | MRR within five returned chunks | Exact retrieved citations resolved | Median database search |
| --- | ---: | ---: | ---: | ---: | ---: |
| Keyword and exact terms | 4/4 | 1.00 | 1.00 | 17/17 | 2.94 ms |
| Semantic | 4/4 | 1.00 | 1.00 | 20/20 | 2.27 ms |
| Hybrid RRF | 4/4 | 1.00 | 1.00 | 20/20 | 2.29 ms |

Four query embeddings took 412.50–558.74 ms each. These search timings come from a shared connection after embedding and exclude citation rereads. Each query had one gold version, so Hit Rate and Recall coincide. Version ranks use the first chunk per version. The smoke observed zero failed searches and no inaccessible retrieved chunks. The embedding response supplied no token accounting, so tokens and cost are unreported. The sample contains no generation or workflow decisions. EVAL-120, claim entailment, decision and resolution correctness, abstention and release safety remain unmeasured.

Separately, the real Gemini SDK in a network-disabled container returned the typed `unavailable` result during generation. Durable intake, crash replay and malformed adapter responses passed in their respective regression suites. The outage probe covered the SDK boundary.

## Phase 3 investigation verification

- The isolated PostgreSQL suite passed 59 tests with the two live adapter tests skipped. The suite included the real adapter outage test in a Docker network that could reach isolated PostgreSQL and had no internet route. A reviewed report persisted as Submitted before the worker obtained `unavailable` from the SDK and handed the ticket to support. The suite also exercised malformed responses, injected ticket and reply text, revoked guidance, an ordinary message during a wait, a negative confirmation, replay of an accepted confirmation, and lease takeover before and after the investigation step commit. These automated workflows use a deterministic provider except for the outage test.
- Live Playwright exercised intake, a cited Linden procedure, an exact version read and explicit employee confirmation on the isolated Compose stack. The final ticket was Resolved, with one model decision, zero diagnostic reads and zero mutations. The initial prompt version withheld guidance because the model listed conditional checks as missing facts. Prompt v2 distinguishes a check inside an applicable procedure from a missing prerequisite and disables automatic function calling.
- For the successful live browser sample, the embedding request took 560 ms and generation took 1,551 ms. Generation reported 281 input tokens, 111 candidate tokens and 392 total tokens. At the generation list rates recorded above, the sample generation estimate is approximately USD 0.00024. Embedding usage and actual billing are unverified. PostgreSQL recorded 2,446 ms active execution across the run and continuation.
- A backup of the isolated `0007_evidence` development database restored into a fresh database with `pg_restore --exit-on-error --single-transaction`. The restored copy upgraded to `0008_investigation`. Counts and row digests matched before and after for 4 users, 3 tickets, 3 runs, 4 jobs, 3 ledger steps, 17 domain events, 17 audits, 6 messages, 25 evidence versions, 30 chunks and 30 vectors. The original deployment was outside the drill.

This preview advances FR-01, FR-02, FR-04, FR-06, FR-07 and FR-12 with partial AC-02, AC-05, AC-06 and AC-07 coverage. The four reviewed report values define the current provider eligibility scope. Broader applicability, engineer suggestions in investigation, the complete handoff contract, the independently reviewed EVAL-120 manifest and full release gates remain open.


## Phase 3 investigation and handoff candidate

This checkpoint uses local changes based on `daadc9d` on `phase-3/evidence-checkpoint`. Migration `0009_investigation_handoff` ran on fresh isolated PostgreSQL and upgraded an existing isolated `0008_investigation` database. The original stack and `origin/main` were preserved. The API and readiness endpoints on the original stack both returned HTTP 200. Docker Desktop's WSL distribution and Docker data disk were found under `D:\DockerDesktopData\DockerDesktopWSL`. The mounted original PostgreSQL volume was `resolveai_postgres_data`.

A custom-format backup of the isolated Phase 3 verification database restored into a new `template0` database in a single transaction. Counts and row digests matched across 14 tables, including 4 users, 3 tickets, 3 runs, 6 jobs, 9 committed steps, 15 domain events, 15 audit rows, 3 messages, 3 waits, 3 investigation attempts, 25 evidence versions, 30 chunks and 30 embeddings.

### Automated verification

- The containerized PostgreSQL suite passed 61 tests with two live adapter tests skipped. This run included the real Gemini SDK transport outage on a network with no internet route. The provider adapter suite with live calls passed all eight tests separately. Worker regression cases used deterministic providers for malformed output, injection, revocation, wait races and fenced takeover. The engineer continuation tests covered queue denial by direct ID, grant loss before consumption, duplicate submission and withholding guidance for incompatible facts.
- Vitest passed all 11 component tests and the production frontend build succeeded. The eight Edge foundation scenarios passed against a separate Phase 2-mode fixture stack. Four Phase 3 Edge tests passed, including reviewed paraphrases across Connectivity, Identity, Collaboration and Applications, an unfamiliar ticket handoff, exact citation reads, authorized engineer continuation and positive and negative confirmation.
- One isolated cold startup exceeded the Compose wait because the worker health probe timed out during Python startup. The same worker later became healthy and had a current database heartbeat before browser verification continued.

### Development retrieval comparison

The same four development queries ran against the same isolated PostgreSQL snapshot with live Gemini Embedding 2 vectors. The smoke has one gold version per query. Citation counts below are eligible exact database reads on returned chunks. No answer grounding or coverage was scored.

| Method | Hit Rate@1 | Hit Rate@5 | Recall@5 | MRR within five returned chunks | Exact citation reads | Median database search |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Keyword | 4/4 | 4/4 | 1.00 | 1.00 | 17/17 | 5.34 ms |
| Semantic | 4/4 | 4/4 | 1.00 | 1.00 | 20/20 | 3.69 ms |
| Hybrid RRF | 4/4 | 4/4 | 1.00 | 1.00 | 20/20 | 3.18 ms |

Query embedding elapsed times were 432.25 to 523.50 ms. The search timings exclude embedding and citation rereads. These samples are development checks.

### Live browser provider metrics

Five Gemini Embedding 2 requests took 463 to 573 ms. Five Gemini 3.1 Flash-Lite decisions took 1,172 to 1,998 ms. All ten provider requests succeeded on the first attempt. The five decisions used 1,459 input tokens and 634 output tokens, 2,093 total. Estimated generation cost was USD 0.0013158 using the standard paid-tier text rates of USD 0.25 and USD 1.50 per million input and output tokens. Embedding tokens and actual billing remain unverified. [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing/#gemini-3.1-flash-lite)

### EVAL-120 and release gates

The review packet contains 120 new fictional reports across 20 separate families, 120 draft labels, 120 setup plans and draft evidence. There are 24 cases per category. Fifty labels are marked for independent adjudication. The packet was kept outside development and runtime data. Two independent human reviews, completed fixture setup, threshold approval and versioned freeze are pending. No held-out cases were run and there are no held-out quality, safety, latency, token or cost estimates.

The category, routing, priority, high-priority safety, clarification, abstention, grounding, coverage, reliability and load gates remain unverified at release scope. The provider path accepts reviewed procedures and bounded paraphrases for four named development services. Unfamiliar or inadequately supported inputs go through the clarification or manual handoff path. Staff suggestions share the one clarification wait. Phase 4 simulator paths and readiness remain open. The prior hosted CI record refers to the preview commit. There is no new release commit, hosted release run, original-stack backup or original-stack upgrade.

## Phase 3 scoring protocol

The proposed gates are machine-readable in `backend/evaluation/thresholds.json`. Route and priority include all labels where the approved field is applicable. Macro F1 averages represented approved categories, with absent predictions counted as misses. Clarification and withholding use adjudicated acceptable states. Mandatory escalation uses marked cases and the final workflow outcome. Gold retrieval metrics use positive eligible-gold cases and exact source/version/section references. Required coverage counts approved required claims. Grounding counts emitted claim units against admissible cited content. The current extractive guidance implementation treats each emitted paragraph as one unit.

Unauthorized disclosures and effects, duplicate effects and false resolutions count violations across all cases. High-priority safety requires every marked case to pass. Missing observations block release and count as missed predictions where applicable. Timing uses nearest-rank p95 on observed intake and actionable workflow responses with missing requests tracked separately. Local in-process harness latency excludes deployed ingress and should be supplemented by deployed latency measurements.

Report all applicable denominators alongside metrics. Capture token counts and attempts at observed provider boundaries. Cost requires an approved rate snapshot. Retrieval keyword/vector/hybrid comparisons, citation validity, recall and MRR remain report-only. No held-out execution or score is recorded before the independent reviews and freeze.

Live harness fault cases use the real Gemini SDK against a local HTTP fixture that sends a transient unavailable response, a quota response or malformed content. Cases record actual adapter attempts and the worker terminal reason. This measures fault handling under controlled responses. Healthy provider operations still reach the configured Gemini service.

### Staged development runner

The isolated runner records the first automated intake before replies and staff actions, the actual worker retrieval query and indexed hits, each event and wait transition, and the final workflow and queue separately. Run it from `backend` with `python -m evaluation.runner evaluation/development --output <path-to-json>` against a fresh disposable PostgreSQL/pgvector server. The CLI expects the administrative connection database to be named `resolveai_eval_admin` and creates a separate migrated database per case. The same driver is exercised by `tests/test_staged_evaluation.py` with `RUN_POSTGRES_AUTH_TESTS=1`. Deterministic mode uses the normal Gemini SDK only against a loopback HTTP test server for declared faults.

An authorized priority override and a staffed assignment are distinct API commands (FR-2/FR-3). A distinction in final queue ownership needs a separately scoped, auditable assignment input. A destination grant by itself does not establish ownership. The evidence and wait checks observe FR-4 and WF-01/WF-02 using normal application paths. The runner represents a committed null category as Other/unknown for scoring and preserves the raw value in the trace. Absolute latency applies to the in-process development harness and includes health-independent API and worker processing, without deployment ingress. The restricted readiness candidate remains behind the existing execution and review guard.

### EVAL-120 restricted package

Build locally with `python -m evaluation.prepare_heldout <candidate-zip> <adjudication-zip> <new-package-directory>` from the committed staged backend. Keep both source archives and all generated package material outside Git. The package contains original case and gate bytes, an allowlisted runtime fixture, independent scoring inputs and a configuration with executable-source hashes. Current evidence versions follow the staged publication snapshot. Wait expiry uses the database clock. Scoring keeps the original release gates and verifies the explicit staff transfers, denial and revocation observations separately.

Use the pinned runner image, mount the staged backend and package read-only, disable networking and invoke `python -m evaluation.runner <package-directory> --preflight` to verify hashes and input structure without database or provider calls. The package manifest is immutable. The runner requires two separate owner records identifying that exact manifest digest, one for freeze with the recorded AI-only review exception and one for benchmark execution. The exception records zero human reviews, prior exposure, shared adjudication and scripted/sampled checks. The local operator must supply records derived from actual owner instructions.

For an authorized run, use a fresh pgvector server on a private network under alias `eval-db`, with memory-backed storage and no published ports. Give only the runner network egress and supply its Gemini credential privately. Both freeze and execution records are required for `python -m evaluation.runner <package-directory> --mode live --allow-frozen --freeze-record <freeze.json> --execution-record <execution.json> --output <restricted-result.json>`. Results include restricted trace data. The measured latency is the in-process API and worker boundary, without deployed ingress. The pinned model IDs identify service endpoints. Gemini does not supply an internal revision in the verified smoke evidence.


### Phase 3 remediation

The staged driver records the requested and observed wait types on a skipped event and captures the unchanged checkpoint. A required skipped event remains a failure. It records claimed worker completion and fences, and compares the employee ticket version and active wait with the durable checkpoint. Missing checkpoints and mismatched observations fail the staged contract. These changes support FR-08, FR-09, FR-12 and AC-05b/AC-07c. At that checkpoint the release hold remained in effect. The original frozen gate definitions were preserved.

The intake category uses visible reviewed service metadata separately from procedure applicability, and individual clarification requires a substantive missing fact from current reviewed candidates. Later replies can support a procedure without rewriting the observed intake checkpoint. These changes support FR-04–08, WF-01/WF-02, AC-05a and AC-06a.


### Multi-round readiness for a fresh held-out release evaluation

Fresh development verification uses `tests/test_clarification_rounds.py` against a disposable PostgreSQL server. Set `RUN_POSTGRES_AUTH_TESTS=1` for deterministic regressions, and set `RESOLVEAI_PHASE3_LIVE=1` with a development Gemini credential and `POSTGRES_DB=resolveai_eval_admin` for live cases. Use `pytest tests/test_clarification_rounds.py -k live` for that live slice. The runner records each reply's wait identity and round, retrieval stage and round, worker fence, read/decision counts and final outcome. Its session reuse exercises the normal authentication policy at five rounds. These test families are exposed development data.

An independent evaluator should author fresh service families outside the repository's development inputs and the exposed EVAL-120 families. Agree the cohorts and independently review the labels and round-level checkpoint expectations before freezing. Cover progress across rounds, competing causes, contradictions, no progress, expired and stale waits, revocation between rounds, urgent handoff and supported confirmation. Keep the original 15 acceptance thresholds. Use separate report-only counts for question repetition, rounds spent and budget ceilings, with the original intake category captured before any replies. Pin the new package and source revision, migration, dependencies and model configuration in its own manifest. The original EVAL-120 packager and authorization rules are specific to the frozen archive. The fresh release package still needs independent creation and explicit freeze and execution authorization. No held-out inputs were executed for this change.

### Phase 3 release evidence

Independent60 passed all 15 original acceptance gates and recorded zero missing or mismatched workflow observations. The owner approved release on 13 December 2026. The [Phase 3 release record](PHASE-3-RELEASE.md) gives the four-run comparison, the three owner-approved exceptions and the evaluated configuration. The historical hold above is superseded for that configuration. Restricted inputs, answers, approvals and execution traces are retained in private storage.

### Workspace handoff and reply quality

A local review found an authorized clarification reply could resume, find no applicable reviewed procedure and safely hand off while the employee saw only a generic status. The employee projection now explains the reason in plain language without exposing raw provider data, staff-only evidence or queue grants. A single contextual conversation action submits an active employee clarification with its wait identifier. Staff public messages and internal notes retain their separate permissions and do not settle employee waits. The existing investigator, routing, retrieval, confirmation and scoring rules are unchanged. This covers FR-02, FR-05, FR-08 and AC-05b and AC-07b. Prior frozen evaluation evidence remains tied to its original runtime.
