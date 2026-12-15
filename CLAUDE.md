# LoadPilot

Multi-tenant freight brokerage platform. Brokerages (tenants) manage loads, carriers
and customers. An AI agent reads inbound carrier emails, uses tools to look up loads
and carriers and apply the brokerage's rate rules, and drafts replies. Anything
uncertain goes to a human review queue; the agent never acts on its own when unsure.

## Stack
- Backend: Python 3.12, FastAPI (async), SQLAlchemy 2.0 (async), PostgreSQL 16 (Docker), Alembic, Pydantic v2, pytest + httpx, ruff
- Auth: JWT access tokens, hashed passwords
- AI: OpenAI API with tool calling; a second provider (Gemini) for model comparison
- Frontend: Next.js + TypeScript (strict), ESLint
- Infra: Docker Compose for Postgres only; GitHub Actions CI; GCP Cloud Run + Cloud SQL + Secret Manager

## Structure
- docker-compose.yml — Postgres service
- backend/app/main.py — FastAPI app, router registration
- backend/app/core/config.py — settings from environment (.env)
- backend/app/core/db.py — async engine + session dependency
- backend/app/core/security.py — password hashing, JWT create/verify, current-user dependency
- backend/app/models/ — SQLAlchemy tables
- backend/app/schemas/ — Pydantic request/response models
- backend/app/api/ — routers, one file per resource
- backend/app/agent/ — LLM agent: prompts, tools, output validation, review routing
- backend/alembic/ — migrations
- backend/tests/ — pytest
- frontend/ — Next.js app; frontend/src/lib/api.ts is the only place that calls fetch
- evals/ — model comparison: sample emails, scripts, results
- docs/decisions/ — tradeoff memos, written for non-engineers

## Commands
Database (from repo root):
- Start: docker compose up -d
- Stop: docker compose down
Backend (from backend/):
- Create venv (first time): python3.12 -m venv .venv
- Activate: source .venv/bin/activate
- Run: uvicorn app.main:app --reload --port 8000
- Test: pytest
- Lint: ruff check . && ruff format --check .
- Migrate: alembic upgrade head
Frontend (from frontend/):
- Run: npm run dev   (port 3000)
- Lint/types: npm run lint && npx tsc --noEmit

## Conventions
- All API routes are under /api
- Backend: type hints everywhere; async def for endpoints and database access; separate Create/Update/Read schemas from the table models
- Schema changes only through Alembic migrations, never create_all in app code
- Return proper HTTP codes (201 create, 204 delete, 401 not logged in, 404 not found, 422 validation)
- Tests use a separate test database, never the dev database
- Frontend: function components + hooks; no `any`; all API calls go through src/lib/api.ts
- Tests required for every endpoint
- Never commit secrets; config comes from .env (example values in .env.example)

## Multi-tenancy (must never break)
- Every tenant-owned table has an indexed org_id column (foreign key to organizations).
- org_id comes only from the logged-in user's JWT. Never from the request body, query string or URL.
- Every query on tenant data filters by the current org_id. A row from another org returns 404, not 403, so other tenants' IDs are not revealed.
- Every endpoint gets a test proving org A cannot read, change or delete org B's data.

## AI agent rules
- Every LLM response is parsed into a Pydantic model before it is used.
- Invalid or incomplete output: retry once with the validation error included; if it still fails, send the email to the review queue. Never crash, never act on unvalidated output.
- Tools only look things up or draft. Nothing is accepted or sent unless it passes the business rules; low-confidence cases go to the review queue.
- Log model name, latency, token usage and outcome for every LLM call (used for model comparison).
- Agent tests use a fake LLM client; no real API calls in pytest.

## Rules
- Propose a plan before making changes; wait for approval
- Do not add dependencies without asking first
- Do not modify files outside the scope of the task
- Never weaken or delete tests to make them pass
- Before finishing: run tests and lint for every part you changed, and fix failures
- One feature per branch (feat/<name>); build only what the current task asks for
