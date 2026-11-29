# ResolveAI

ResolveAI is an IT support workspace. Phase 2.2 adds the application shell, operational endpoints, database migration, and local build and test workflow. The Tickets page previews the location of future ticket intake and history. See the [Phase 1 requirements](docs/PRD.md) and [remaining foundation gates](docs/ROADMAP.md#phase-2-foundation-exit).

## Start on Windows

Start Docker Desktop in Linux container mode. Open a new PowerShell window in the repository and run:

```powershell
docker version
docker compose version
Copy-Item .env.example .env
notepad .env
```

Use the copy step on first setup. Fill in `POSTGRES_PASSWORD` with a new local password. A random hex value is convenient for Compose. Keep the same database name, user, and password when using an existing volume. Compose injects these values into the backend and database containers. The web build receives none of them.

```powershell
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 120
docker compose ps -a
```

Open [the workspace](http://127.0.0.1:8080/) or load [Tickets](http://127.0.0.1:8080/tickets) and [System status](http://127.0.0.1:8080/status) directly. Refreshing either route should keep you on that page. By default, only the frontend port is published and it is bound to the local machine. This stack is for local development.

## Verify the stack

```powershell
curl.exe -fsS http://127.0.0.1:8080/api/v1/health
curl.exe -fsS http://127.0.0.1:8080/api/v1/ready
docker compose run --rm --no-deps migrate
docker compose exec -T db psql -U resolveai -d resolveai -c "SELECT version_num FROM alembic_version"
docker compose exec -T db psql -U resolveai -d resolveai -c "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
```

Liveness returns `{"status":"ok"}`. Readiness returns `{"status":"ready"}` once PostgreSQL is reachable, Alembic matches the code's migration head, and pgvector is installed. Otherwise it returns HTTP 503 with `{"status":"unavailable"}`. Both endpoints are reachable through the frontend's origin. The initial revision is `0001_enable_vector`. Substitute your database name and user in the SQL commands if you changed them.

Compose waits for PostgreSQL to accept connections, runs Alembic once, then starts FastAPI after the migration exits successfully. The frontend waits for the API readiness check. PostgreSQL stores its files in the `resolveai_postgres_data` named volume. Use `docker compose stop` to pause the stack while keeping the containers and data.

## Run tests locally

Use Python 3.13 and Node.js 22.12 or later in the Node 22 series.

```powershell
Push-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m pytest
Pop-Location

Push-Location frontend
npm.cmd ci
npm.cmd test
npm.cmd run build
Pop-Location
```

Pytest checks the endpoint contracts and database failure handling. Vitest and React Testing Library exercise routing, keyboard focus, loading, readiness, and retry. GitHub Actions adds a real Compose build, migration replay, a SQL vector operation, API proxy checks, and a direct page request. For frontend development, `npm.cmd run dev` uses Vite's proxy to a backend at `127.0.0.1:8000`. The Compose path serves the built frontend with Nginx on port 8080.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `docker` is unrecognized | Open a new PowerShell window after installing Docker Desktop. If needed, add Docker Desktop’s `resources\bin` directory to the current PowerShell window’s PATH. User installs may place it under `%LOCALAPPDATA%\Programs\DockerDesktop`. |
| Docker has a client but no server | Open Docker Desktop, wait for its engine to start, then rerun `docker version`. |
| Build reports insufficient space | Check the drive holding Docker Desktop’s disk image as well as the project drive. Free space or move Docker storage using Docker Desktop settings before retrying. Preserve the database volume. |
| Port 8080 is taken | Set `RESOLVEAI_PORT=8081` in `.env`, run Compose again, and use port 8081 in your browser. |
| Migration exited with code 0 | This is the expected result for the one-shot migration. For a nonzero exit, run `docker compose logs --tail=50 db migrate api`. |
| Database credentials were changed after first boot | PostgreSQL initializes its credentials when the volume is created. Restore the original local values or deliberately change the role password in PostgreSQL and update the API configuration to match. |
| Status is unavailable or the browser returns a gateway error | Check `docker compose ps -a` and `docker compose logs --tail=50 db migrate api frontend`. Readiness requires the schema head and pgvector as well as the database connection. |

## How the pieces fit

React renders the workspace, TypeScript checks its data shapes, Tailwind supplies styling utilities, and React Router selects the view from the URL. Vite turns frontend source into files that Nginx can serve. TanStack Query manages service status requests and their loading, error, and retry states.

FastAPI handles HTTP requests. Pydantic checks configuration and defines response shapes. SQLAlchemy manages database connections through Psycopg, the PostgreSQL driver. Alembic applies numbered database changes, including enabling pgvector so PostgreSQL can store and compare vectors in later work. Docker Compose starts these parts together. Nginx serves the web page and forwards `/api/` requests to FastAPI, so the browser uses one address for both.

Authentication, ticket persistence and lifecycle, workers, LangGraph, Gemini, and retrieval are later work. The seven foundation gates remain in the [roadmap](docs/ROADMAP.md#phase-2-foundation-exit).
