# ResolveAI coding-agent instructions

_Phase 1 package v1.3 · Design for owner review._

## Scope and authority

Review [PRD](docs/PRD.md) and the relevant contracts before implementation work. This package is Phase 1 documentation. Begin engineering only under a separate implementation request after the design review. Preserve requirement and acceptance IDs when revising designs. Raise contradictions explicitly and record any agreed changes in affected documents together.

- Read [Architecture](docs/ARCHITECTURE.md) for module ownership and deployment, [Database](docs/DATABASE.md) for persistence, and [API](docs/API.md) for wire contracts.
- Read [Workflows](docs/WORKFLOWS.md) and [Security](docs/SECURITY.md) before changing lifecycle, retrieval, tool or approval behavior.
- Use [Roadmap](docs/ROADMAP.md), [Datasets](docs/DATASETS.md) and [Evaluation](docs/EVALUATION.md) for fixture boundaries and acceptance evidence.

## Engineering conventions

Keep the React/Vite TypeScript frontend and FastAPI/Python backend in a modular monolith with an entry point for the worker. Use the documented stack, shared domain authorization, explicit Pydantic contracts, SQLAlchemy transactions and Alembic migrations. Keep database, API and workflow states independent. Use deterministic test providers and controllable time. Never place authorization in prompts or rely on client filters. Keep employee and internal projections distinct.

Write focused changes. Reuse domain services and existing module boundaries. Use typed errors, explicit transaction boundaries and structured sanitized telemetry. Include migration constraints for uniqueness and concurrency, and verify data compatibility for established deployments. Keep secrets and fixture credentials out of runtime logs. Use isolated stores for destructive fixture resets. Avoid adding infrastructure and agents when the documented design covers the use case.

## Completion evidence

Map changes to affected FR/NFR/WF and AC IDs. Run applicable Pytest, Vitest, React Testing Library and Playwright checks, including real PostgreSQL for atomicity, fencing and vector authorization changes. Reproduce a documented regression by using controlled fixtures; avoid modifying held-out cases to fit outputs. Report verified commands, scope, results, limitations and untested items. Preserve release-gating coverage and do not claim implementation or evaluation evidence that was not observed.

## Phase checkpoints and evidence

Treat Phase 1 owner approval and separate engineering authorization as pending. For Phase 2 record FND-01–07 and the saver integration spike in [Roadmap](docs/ROADMAP.md) and [Evaluation](docs/EVALUATION.md). Keep PostgreSQL authoritative and enforce fencing on checkpoint and pending-write paths. Preserve intake without Gemini, scope direct IDs, and exercise worker crash replay on real PostgreSQL.

Keep feature modules and repository boundaries explicit. Document startup settings and secret injection. Implement validation, loading, empty and error states on the normal routes. At each Git checkpoint synchronize impacted design docs and capture regression evidence and a learning note. Use verified provider settings for live smoke tests. Before portfolio delivery assemble the README, diagrams, datasets, reports, screenshots, presentation, demo video, résumé descriptions and hypothetical FDE pilot plus the interview guide. Base all implementation claims on observed evidence.
