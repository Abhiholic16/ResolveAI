# ResolveAI

ResolveAI is an IT support workspace. Phase 2.4 adds employee ticket intake and conversations, scoped support queues, and a manual ticket lifecycle to the signed-in workspace. See the [Phase 1 requirements](docs/PRD.md) and [foundation gates](docs/ROADMAP.md#phase-2-foundation-exit).

## Start on Windows

Start Docker Desktop in Linux container mode and open PowerShell in the repository. On first setup, copy the settings template and fill in `POSTGRES_PASSWORD` with a private local password. Reuse the original database settings for an existing volume.

```powershell
docker version
docker compose version
Copy-Item .env.example .env
notepad .env
```

```powershell
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 120
docker compose ps -a
```

Open [Sign in](http://127.0.0.1:8080/login) or [System status](http://127.0.0.1:8080/status). Only the frontend port is published, bound to the local machine. Use exactly the browser origin configured for authentication.

## Seed and sign in to the local demo

The normal startup never creates accounts. Choose a unique demo-only password of 16â€“256 characters and save it privately in a password manager. Enter it when prompted below. Docker temporarily passes it to a one-shot seed container. The command prints only a completion message.

```powershell
$demoPassword = Read-Host 'New local synthetic demo password' -AsSecureString
$env:DEMO_SEED_PASSWORD = [System.Net.NetworkCredential]::new('', $demoPassword).Password
try {
    docker compose run --pull never --rm --no-deps -T -e DEMO_SEED_PASSWORD api python -m app.seed_demo
} finally {
    Remove-Item Env:DEMO_SEED_PASSWORD
    $demoPassword.Dispose()
}
```

Sign in with one of the following identifiers and the password you supplied. Sign out between roles.

| Login | Workspace areas |
| --- | --- |
| `employee` | [My tickets](http://127.0.0.1:8080/tickets) |
| `engineer` | [Support queues](http://127.0.0.1:8080/queues) for Manual Triage and Identity |
| `approver` | Identity support queue and [approval review](http://127.0.0.1:8080/approvals) |
| `admin` | [Operations](http://127.0.0.1:8080/operations) and live readiness |

Rerun the same command to verify idempotency. Existing identities, hashes and grants stay as stored, including revocations. The seed adds the new backlog and destination grants to the known synthetic engineer if those rows are missing. The originally seeded password remains valid for those identities. If it is lost, use a new isolated demo project and volume. Leave the existing project intact.

## Verify migrations and services

```powershell
curl.exe -fsS http://127.0.0.1:8080/api/v1/health
curl.exe -fsS http://127.0.0.1:8080/api/v1/ready
docker compose run --pull never --rm --no-deps migrate
docker compose exec -T db psql -U resolveai -d resolveai -c "SELECT version_num FROM alembic_version"
docker compose exec -T db psql -U resolveai -d resolveai -c "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
docker compose exec -T db psql -U resolveai -d resolveai -c "SELECT '[1,2,3]'::vector <-> '[1,2,3]'::vector"
docker compose logs --tail=30 db migrate api frontend
```

Alembic adds the ticket schema at `0003_tickets` and the append-only history guards at `0004_ticket_history_guards`, after `0002_auth`. The one-shot migration should exit with status 0. Liveness returns `{"status":"ok"}`. Readiness returns `{"status":"ready"}` when PostgreSQL, the current migration head, and pgvector are available and HTTP 503 otherwise. Substitute your database name and user in SQL commands if you changed them. `docker compose stop` pauses the stack and preserves the named PostgreSQL volume.

## Configuration

| Setting | Behavior |
| --- | --- |
| `RESOLVEAI_PORT` | Local frontend port. Defaults to 8080. |
| `AUTH_ORIGIN` | Exact browser origin including scheme and nondefault port, with no trailing slash. Local Compose defaults to `http://127.0.0.1:<RESOLVEAI_PORT>`. |
| `AUTH_LOCAL_HTTP` | Local Compose explicitly enables loopback HTTP. The standalone API defaults to disabled. Set this to `false` for HTTPS deployments. |
| `AUTH_ORGANIZATION` | Organization slug for login lookup. Local demo seeding requires `resolveai-demo` and a loopback HTTP origin. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Local database credentials passed to the backend and PostgreSQL. The web build receives none of them. |

A hosted deployment needs its actual HTTPS origin, TLS at the reverse proxy, `AUTH_LOCAL_HTTP=false`, privately provisioned identities and grants, and database privileges appropriate to each service. The supplied Compose configuration is for local use. The demo accounts share a caller-chosen password solely for isolated synthetic use. The seed command is disabled outside the local demo configuration.

## Run tests

Use Python 3.13 and Node.js 22.12 or later in the Node 22 series. To run Pytest with the PostgreSQL integration cases, start Compose and run this from the repository root. The tests create and drop only their randomly named test database. The PostgreSQL test role needs database creation privileges.

```powershell
docker compose run --pull never --rm --no-deps -T --user root -e RUN_POSTGRES_AUTH_TESTS=1 -v "${PWD}/backend:/tests:ro" api sh -c "pip -q install -r /tests/requirements-test.txt && cd /tests && python -m pytest -p no:cacheprovider"

Push-Location frontend
npm.cmd ci
npm.cmd test
npm.cmd run build
Pop-Location
```

For browser smoke tests, seed an isolated demo stack using the procedure above. Set `DEMO_BASE_URL` if it uses a port other than 8080. Run from the seeded stack's repository with its demo password. This suite uses Edge when available. To use Chromium, omit `DEMO_BROWSER_CHANNEL` and run `npx.cmd playwright install chromium` from `frontend` first.

```powershell
$env:DEMO_BROWSER_CHANNEL = 'msedge'
$demoPassword = Read-Host 'Password used to seed the synthetic demo' -AsSecureString
$env:DEMO_SEED_PASSWORD = [System.Net.NetworkCredential]::new('', $demoPassword).Password
Push-Location frontend
try {
    npx.cmd playwright test
} finally {
    Pop-Location
    Remove-Item Env:DEMO_SEED_PASSWORD
    $demoPassword.Dispose()
}
```

To keep smoke tests separate from your normal stack, set `$env:RESOLVEAI_PORT='8083'` and `$env:DEMO_BASE_URL='http://127.0.0.1:8083'` in a separate terminal, then use `docker compose -p resolveai-auth-smoke` for the startup and seed commands. If you have overridden `AUTH_ORIGIN`, set it to the same smoke-test origin in that terminal. Rapid reruns may hit the five-minute per-login throttle. Allow the window to elapse.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Docker or its credential helper is unrecognized | For a per-user Docker Desktop install run `$env:Path = "$env:LOCALAPPDATA/Programs/DockerDesktop/resources/bin;$env:Path"` in the current terminal. |
| Docker has a client but no server | Start Docker Desktop and rerun `docker version` after its engine starts. |
| Sign-in reports an invalid origin | Compare the exact browser address with `AUTH_ORIGIN`. `localhost` and `127.0.0.1` are distinct origins. |
| Sign-in reports too many attempts | Allow the login window to elapse. The database permits five attempts per identifier per five minutes and 60 across the instance per minute. |
| Correct demo password is rejected after a rerun | Use the password originally seeded into that volume. The seed preserves existing hashes. |
| Readiness is unavailable | Check `docker compose ps -a` and the service logs. Keep PostgreSQL credentials aligned with the existing volume. |

## How authentication works

The API uses Argon2id to check a salted password hash. A successful login creates a random session ID and invalidates the session presented with the login request. The browser receives an HttpOnly SameSite cookie. PostgreSQL keeps only a hash of the session ID, with an eight-hour expiry. HTTPS origins also receive the Secure cookie flag. Unsafe requests require the configured origin. Login requires a custom request header, and authenticated writes require the CSRF token returned by the API for that specific session.

FastAPI reads current role and grant records on each protected request. The UI uses the session response to show appropriate routes, rechecks on focus and periodically, and clears workspace query data when identity or grants change. Logout revokes the session in PostgreSQL and expires the cookie. The role views show scope and real readiness. Approval decisions, audit views, providers and retrieval remain later work. Hosted readiness also requires separate database privileges and a retention policy for session and throttle records. See the [Phase 2.3 checkpoint](docs/ROADMAP.md#phase-23-authentication-and-workspace-checkpoint).

## Try the ticket lifecycle

1. Sign in as the employee. Open **My tickets**, select **New ticket**, enter a summary and description, and select who is affected. After submission, record the reference and post a follow-up in the conversation.
2. Sign in as the engineer. Open **Support queues** and choose that Submitted ticket. Assign it to Manual Triage and optionally yourself, then verify impact and urgency under **Update triage**. The server validates priority against the v1.3 matrix.
3. Post a public reply and an internal note. Resolve with a public outcome, then close. Sign back in as the employee to see the ticket, public reply and outcome, or reopen it with a reason. The employee conversation excludes internal notes.

The browser sends requests through Nginx to FastAPI. The session identifies the requester and the database checks current grants. One PostgreSQL transaction writes the ticket, initial event, audit, run, queued job and submission key before the API returns success. React then opens the returned ticket and reloads affected ticket lists. A retry with the same submission key can recover the ticket ID if the original response was lost.

When staff change the ticket, they send the version they saw. The first successful change advances that version. A competing change using the old version returns a conflict and the page reloads the current state. The accepted change and its audit entry commit together. The audit links the actor, reason, request and resulting version. The job is durable before the Phase 2.5 worker processes it. Claiming a ticket manually fences any outstanding automation.

See the [Phase 2.4 evaluation checkpoint](docs/EVALUATION.md#phase-24-ticket-verification-checkpoint) for the evidence and outstanding gate criteria.

## Phase 2.5 worker and recovery

A background worker is a separate process that completes work after the web API responds. When an employee submits a ticket, the API saves the ticket and its job in the same PostgreSQL transaction. This keeps submission responsive and preserves queued work across restarts. The worker service starts after the API and database are ready. Set `WORKER_PAUSED=true` and recreate the worker to inspect the queue without processing it.

- Start with [the worker entry point](backend/app/worker.py). LangGraph runs two small steps. It records intake and then confirms the recorded result. The graph leaves the ticket Submitted and available for manual triage. No provider is needed.
- Read [the PostgreSQL job store](backend/app/worker_store.py) for claiming and retries. A lease temporarily gives one worker ownership of a job. Every claim increments a fence, which is a number that identifies the attempt. Heartbeats show that the worker is polling and renew the lease when execution begins. A stale owner cannot write after its lease expires, even if it starts running again.
- Read [the checkpoint saver](backend/app/worker_checkpoint.py) alongside [the migration](backend/migrations/versions/0005_worker_recovery.py). A checkpoint saves graph progress. Pending writes save intermediate node output. The saver validates ownership and writes with the same PostgreSQL transaction. Recovery reads the committed step record and skips the finished node. Older pending output cannot establish a completed step.
- Read [the recovery tests](backend/tests/test_worker.py) to see idempotency in practice. A stable step key means repeated delivery produces one committed effect. One test kills the worker before the change commits. Another kills it after commit but before the next checkpoint. Ask which PostgreSQL record settles what happened in each case. The same question matters for enterprise agents that call external systems, where a committed receipt is needed to resolve an ambiguous outcome.

Use `docker compose ps -a` to see worker health and `docker compose logs worker` to view structured job events. Logs include job and run IDs, fence, attempt and outcome. To inspect backlog counts, run `SELECT state, count(*) FROM jobs GROUP BY state ORDER BY state;` in PostgreSQL. Retries after workflow errors are scheduled with exponential delay, with up to three execution attempts. Recovering a committed step can use one additional attempt if the prior worker died. Failed jobs leave the ticket available to staff.

See the [Phase 2.5 evaluation checkpoint](docs/EVALUATION.md#phase-25-worker-verification-checkpoint) for verification and the [database contract](docs/DATABASE.md#phase-25-worker-schema-checkpoint) for recovery rules.

## Phase 2.6 durable clarification

Set `DEMO_CLARIFICATION_ENABLED=true` in an isolated, seeded Compose project. Submit a ticket with the exact summary `[ResolveAI demo] Request clarification`. The deterministic worker asks one public question and waits up to 24 hours. The employee can post an ordinary message or explicitly send a clarification. A reply or timeout moves the ticket to Manual Triage for staff follow-up.

- [The wait commands](backend/app/human_waits.py) lock the ticket and wait, then check the PostgreSQL deadline. Closure, the event, the audit entry and the continuation job commit together. A retried request returns the same message. Later replies remain visible in history.
- [The workflow](backend/app/worker.py) uses LangGraph `interrupt` and `Command(resume=...)`. After a restart or takeover, it reconstructs the interrupt from the stable wait ID and the committed intake step. The continuation consumes the outcome recorded in PostgreSQL.
- [The worker store](backend/app/worker_store.py) renews the lease during execution. The [checkpoint saver](backend/app/worker_checkpoint.py) checks the same fence as ledger writes. Expired or superseded attempts lose write authority. Checkpoint cleanup protects active and waiting runs.
- [The restore drill](docs/EVALUATION.md#phase-26-backup-and-restore) shows how to recover the database in isolation and verify that queued work still dispatches exactly once.

Persisted outcomes give operators an audit trail and let work resume after a deployment or outage while people continue to respond on their own schedule.

## Phase 3 evidence checkpoint

The isolated retrieval slice stores reviewed fictional KB articles and staff-only historical cases. Import is provider-free. Start a separate Compose project, migrate it, and seed the synthetic demo organization and queues before running an import. The commands below assume the backend image has been built and the command runs from the repository root.

```powershell
docker compose -p resolveai-phase3-check up -d --wait db
docker compose -p resolveai-phase3-check run --rm --no-deps migrate
docker compose -p resolveai-phase3-check run --rm --no-deps -e DEMO_SEED_PASSWORD=isolated-fixture-only migrate python -m app.seed_demo
docker compose -p resolveai-phase3-check run --rm --no-deps -v "$((Get-Location).Path)/data:/data:ro" migrate python -m app.evidence_ingest --organization resolveai-demo --import-file /data/evidence/fictional-approved-v2.json
```

For opt-in live verification, use a disposable backend container with the ignored local environment file passed via `--env-file`. Run `python -m app.evidence_ingest --organization resolveai-demo --backfill 50` on the isolated network with `POSTGRES_HOST=db`. Run the two live provider tests with `RESOLVEAI_GEMINI_SMOKE=1`. See the [checkpoint report](docs/EVALUATION.md#phase-3-evidence-storage-and-search-checkpoint) for observations and remaining gates.

For the expanded development set, repeat the import command with `--import-file /data/evidence/fictional-development-v2.json` using the same evidence-directory mount. Then backfill the missing vectors in the isolated database. Both import and backfill can be replayed. See the [corpus inventory](docs/DATASETS.md#phase-3-development-corpus-expansion) for composition and chunking.

## Phase 3 investigation candidate

Set `PHASE3_INVESTIGATION_ENABLED=true` on an isolated Compose stack to select the new graph for newly submitted tickets. Leave the setting unset for the Phase 2 flow. Rebuild the API and worker, migrate to `0009_investigation_handoff`, seed the synthetic demo organization, import both development evidence files, and backfill their embeddings. The worker reads `GEMINI_API_KEY` from the ignored Compose environment. The API and frontend do not receive that key from Compose.

For a guided demo, submit an individual-impact report with this exact reviewed description.

> The Linden VPN app reports LV-104 before the sign-in screen on a new network.

The worker can suggest the cited guide if the current procedure and model decision agree. The employee can then confirm success or continue with Support. The four reviewed procedures also accept bounded paraphrases that preserve their applicability facts. An unfamiliar individual report receives one clarification round. A scoped engineer can submit a verified internal suggestion during that same wait. A supported suggestion continues the run and still requires an employee-confirmed outcome. A broad or team report with unverified impact reaches Manual Triage for urgent review.

Run the opt-in browser check against a fresh synthetic stack with `DEMO_PHASE3_BROWSER=true`, `DEMO_BASE_URL`, and the seed password set in the test process. From the repository root use `npm --prefix frontend exec -- playwright test --config frontend/playwright.config.ts investigation.spec.ts`.

The [Phase 3 verification record](docs/EVALUATION.md#phase-3-investigation-and-handoff-candidate) distinguishes live verification, deterministic regression cases and gates that remain open.
