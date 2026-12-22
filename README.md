# LoadPilot

[![CI](https://github.com/Pranai321/loadpilot/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Pranai321/loadpilot/actions/workflows/ci.yml)

A multi-tenant platform for freight brokerages. An AI agent reads carrier emails and drafts replies based on each brokerage's rate rules, and a broker reviews them in a Next.js workspace. Only counters can be sent without a review, if the brokerage switches that on.

## Status

- ✅ Postgres 16 in Docker Compose, async FastAPI, `/api/health` that queries the database
- ✅ Tenant-scoped data model (organizations, users, carriers, loads, inbound emails, LLM calls) with Alembic migrations
- ✅ JWT auth: signup, login, `/me`; Argon2 password hashing
- ✅ Load and carrier APIs with tenant isolation tests
- ✅ GitHub Actions CI (lint + tests on every PR)
- ✅ AI email agent: tool calling (`find_load`, `get_carrier`, `check_rate_rules`, `draft_reply`), Pydantic validation, one retry, then a human review queue; never acts on unvalidated output
- ✅ Next.js review queue (login, approve/reject)
- ✅ Automatic processing: a background worker runs the agent on every new email
- ✅ Gmail intake: new emails in a connected inbox are picked up automatically
- ✅ Gmail replies: an approved reply is sent to the carrier in the same email thread
- ✅ Negotiation: up to 5 counters per carrier and load; counters are sent automatically, accepts wait for a broker
- ✅ Load offers: a broker emails a new load to chosen carriers; replies become negotiations
- ✅ Broker workspace: dashboard, loads and carriers pages
- ✅ Model comparison: gpt-5.6-luna vs gpt-5.6-terra on 22 labeled emails (accuracy, consistency, latency, cost); reports in evals/results/
- ⏳ Tradeoff memo for non-engineers
- ✅ Deployed on GCP: Cloud Run (backend with worker, poller and sender; frontend), Cloud SQL, Secret Manager

✅ done, ⏳ planned

## Architecture

Everything shown exists today and runs on Google Cloud Run with Cloud SQL.

```mermaid
flowchart LR
    broker[Broker] --> web[Next.js workspace]
    web --> api[FastAPI]
    api --> db[(Postgres 16)]
    api --> agent[AI email agent]
    agent --> openai[OpenAI API]
    agent --> queue[Human review queue]
    queue --> web
```

## Design decisions

**Tenant isolation**
- `org_id` comes only from the signed JWT, never from the request.
- Every tenant table has an indexed `org_id`.
- Uniqueness is per tenant: two brokerages can use the same load `reference_number` or carrier `mc_number`.
- A composite foreign key means a load can only reference a carrier from the same organization. The database enforces this, not just the app.

**Data integrity**
- Money is stored as `Numeric(10, 2)`, not floating point.
- A `CHECK` constraint limits load status to `open`, `covered`, `delivered` or `cancelled`.
- The schema changes only through Alembic migrations.
- A load is booked only when a broker approves an accept draft, inside one transaction with a row lock on the load, so two approvals can't double-book it.

**Auth**
- Login returns the same 401 for an unknown email and a wrong password, so a failed login does not show whether the email exists.

**AI agent**
- The LLM only looks things up and drafts. Accept, counter or decline comes from plain Python rate rules, and the agent's answer must match them.
- An offer above the load's max rate gets a counter: up to five, in equal steps from the posted rate to the max. Then a broker takes over. Decline is only for a load that is no longer open.
- Counters can be sent automatically because plain code sets the price and checks the text: any doubt, such as a second price, a price a broker edited, a newer email or a reply that was not delivered, leaves the counter for a broker. Accepts always wait for a broker.
- Every model output is parsed with Pydantic and checked against the email: the offered rate and the load number must appear in it, or in a negotiation follow from the earlier messages. Invalid output gets one retry with the error, then goes to the human review queue.
- An unknown load or sender, low confidence, a provider error or too many steps also go to review, with a reason. Except for automatic counters, nothing is sent without a broker's approval.
- Tools are bound to the email's organization in code: the model never supplies `org_id` and is never told a load's maximum rate.
- The background worker takes the oldest pending email with `FOR UPDATE SKIP LOCKED`, so several workers can run at once without processing the same email twice, and an email whose worker stops halfway stays pending.
- Gmail intake stores each message once, by its unique Gmail message id, and the brokerage comes from configuration, never from anything in the email.
- An approved reply is saved in the same transaction as the booking, an automatic counter in the same transaction as the agent's result, and a background sender sends it. An unclear failure, such as a timeout, is never sent again automatically, so a carrier never gets the same reply twice.
- A human approves or rejects every draft that is not an automatic counter, and the app records who did it and when.
- Load offers use a fixed template, never AI, and state only the posted rate, never the max. Each carrier gets one offer per load, enforced by a unique index. The offer is the first message and the first step of the negotiation, so the first counter is the second step, and "yes" means the offered rate. A carrier who replies only STOP or UNSUBSCRIBE is opted out without a model call and gets no more offers until a broker undoes it.
- Deterministic guardrails, found by the model comparison, keep the cheaper model safe: a load reference is found with or without a prefix such as "LD-" or "Load no.", an email that mentions several of the brokerage's loads, or an offer that looks per mile or far below the posted rate, goes to review with its decision cleared, so approving it books nothing, and a load number never counts as a price.

**Testing**
- Tests run the real migrations against a separate test database. They refuse to run against the development database.

## Tech stack

- **API:** Python 3.12, FastAPI (async), Pydantic v2
- **Database:** PostgreSQL 16, SQLAlchemy 2.0 (async, asyncpg), Alembic
- **Auth:** JWT (PyJWT), Argon2 (pwdlib)
- **Tests and lint:** pytest, httpx, ruff
- **AI:** OpenAI API with tool calling
- **Frontend:** Next.js, TypeScript (strict), ESLint
- **Local infrastructure:** Docker Compose (Postgres only)

## Run it locally

You need Docker and Python 3.12, plus Node 20+ for the frontend.

**1. Create the config file** (from the repo root)

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Edit `.env`:
- Set `JWT_SECRET_KEY` to the value printed above.
- Replace `change-me` with one password in `POSTGRES_PASSWORD`, `DATABASE_URL` and `TEST_DATABASE_URL`. Use only letters and numbers, because it is part of a URL.
- To run the agent on every new email automatically, set `AUTO_PROCESS_EMAILS=true`, `OPENAI_API_KEY` and `OPENAI_MODEL`. This calls OpenAI and costs money, also for emails that are already pending.

**2. Start Postgres** (from the repo root)

```bash
docker compose up -d --wait
```

This starts Postgres on port 5433. The first start also creates the test database.

**3. Install, migrate and run**

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/docs for the interactive API docs.

**4. Run the frontend** (in a second terminal, from the repo root)

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Open http://localhost:3000 and log in with a user created through `/api/auth/signup`.

**Connect a Gmail inbox** (optional; by default a reply is sent only after a broker approves it)

1. In Google Cloud, enable the Gmail API, set up the OAuth consent screen (add the inbox as a test user) and create an OAuth client of type "Desktop app". Save its JSON file as `~/.loadpilot/client_secret.json`.
2. From `backend/` with the virtual environment active, run `python -m app.gmail.login`. Log in to the inbox in the browser and allow both permissions. It prints the connected address.
3. In `.env`, set `GMAIL_POLL_ENABLED=true` and `GMAIL_ORG_ID` to your brokerage's id (`org_id` in `GET /api/auth/me`), then restart the API. The first start also imports the last two days of the inbox.
4. To send approved replies and load offers from this inbox, also set `GMAIL_SEND_ENABLED=true` and restart the API. An email goes only to a carrier's address stored in LoadPilot. A STOP reply is handled when the agent processes the email, so turn on `AUTO_PROCESS_EMAILS=true` too.
5. To send counters without an approval, also set `AUTO_SEND_COUNTERS=true` and restart the API. This needs `GMAIL_SEND_ENABLED=true` and `AUTO_PROCESS_EMAILS=true`.

Production would use Gmail push through Pub/Sub instead of polling, and one connected inbox per brokerage.

**Run the model comparison** (from the repo root; calls OpenAI and costs money): `backend/.venv/bin/python evals/run_comparison.py --models gpt-5.6-luna gpt-5.6-terra --runs 3`

### Tests and lint

Run these from `backend/` with the virtual environment active and Postgres running:

```bash
pytest
ruff check . && ruff format --check .
```

Frontend lint and type check, from the repo root:

```bash
cd frontend && npm run lint && npx tsc --noEmit
```

## Deploy to Google Cloud

What runs where:
- **Backend** on Cloud Run with exactly one instance (min 1, max 1) and CPU always allocated, because the same process runs the email worker, the Gmail poller and the Gmail sender.
- **Frontend** on Cloud Run, as a Next.js standalone server.
- **Database** on Cloud SQL (Postgres 16), reached through the Cloud SQL Unix socket: `DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@/DBNAME?host=/cloudsql/PROJECT:REGION:INSTANCE`.
- **Secrets** in Secret Manager: `DATABASE_URL`, `JWT_SECRET_KEY` and `OPENAI_API_KEY` as environment variables, and the Gmail token as a read-only file at `/secrets/gmail/gmail_token.json`. Other settings come from `deploy/backend.env.yaml` (copy `deploy/backend.env.example.yaml`; the real file is gitignored).

Order:
1. Create the Artifact Registry repository, the database and its user, the secrets and the backend's service account (Cloud SQL Client and Secret Manager Secret Accessor only).
2. Build the backend image: `gcloud builds submit backend --config deploy/cloudbuild-backend.yaml --substitutions=_TAG=<git sha>`. Cloud Build builds for linux/amd64, which Cloud Run needs.
3. Run the migrations: a Cloud Run job with the backend image runs `alembic upgrade head` against Cloud SQL. Run it again after every deploy that adds a migration.
4. Deploy the backend, then build the frontend with the backend's URL (`_API_URL`, read at build time) and deploy it.
5. Set `CORS_ORIGINS` on the backend to the frontend's URL.

Logs from the worker, poller and sender go to stdout, so they appear in Cloud Run logs.

## API so far

| Method | Path | Auth | What it does |
| --- | --- | --- | --- |
| GET | `/api/health` | No | Queries the database; returns 200, or 503 if it is unreachable |
| POST | `/api/auth/signup` | No | Creates an organization and its first user; returns a token |
| POST | `/api/auth/login` | No | Takes form fields `username` (the email) and `password`; returns a token |
| GET | `/api/auth/me` | Bearer token | Returns the logged-in user's id, email and `org_id` |
| POST | `/api/carriers` | Bearer token | Creates a carrier; 409 if the MC number is already used in the organization |
| GET | `/api/carriers` | Bearer token | Lists carriers; optional `limit` and `offset` |
| GET | `/api/carriers/{id}` | Bearer token | Returns one carrier |
| PATCH | `/api/carriers/{id}` | Bearer token | Changes only the fields sent; `opted_out: false` undoes a carrier's STOP |
| DELETE | `/api/carriers/{id}` | Bearer token | Deletes a carrier; its loads stay, without a carrier |
| POST | `/api/loads` | Bearer token | Creates a load; 409 if the reference number is already used in the organization |
| GET | `/api/loads` | Bearer token | Lists loads; optional `status`, `carrier_id`, `limit` and `offset` |
| GET | `/api/loads/{id}` | Bearer token | Returns one load |
| PATCH | `/api/loads/{id}` | Bearer token | Changes only the fields sent |
| DELETE | `/api/loads/{id}` | Bearer token | Deletes a load and its load offers |
| POST | `/api/loads/{id}/offers` | Bearer token | Queues an email offering the load to each of `carrier_ids` (1 to 100); skips carriers who opted out or already got it; 404 for an unknown load or carrier, 409 if the load is not open or sending is off |
| GET | `/api/loads/{id}/offers` | Bearer token | Whether sending is on, and each carrier the load was offered to, with the email's status, `sent_at` and error |
| POST | `/api/emails` | Bearer token | Stores an inbound carrier email with status `pending`; stands in for a real mail webhook |
| GET | `/api/emails` | Bearer token | Lists emails, newest first; optional `status`, `load_id`, `carrier_id`, `limit` and `offset` |
| GET | `/api/emails/{id}` | Bearer token | Returns one email with its agent results, LLM calls, the status of its reply and the earlier messages about the load |
| POST | `/api/emails/{id}/process` | Bearer token | Runs the AI agent on a `pending` email: stores a draft or sends it to review, and never emails the carrier; 409 if not pending, 503 if OpenAI is not configured |
| POST | `/api/emails/{id}/approve` | Bearer token | Approves a `drafted` or `needs_review` email; optional `reply_text` replaces the draft; 422 if there is no draft and no `reply_text`, 409 if not awaiting review. With `GMAIL_SEND_ENABLED`, the reply to a Gmail email is queued and sent to the carrier |
| POST | `/api/emails/{id}/reject` | Bearer token | Rejects a `drafted` or `needs_review` email with a required `reason`; 409 if not awaiting review |
| GET | `/api/dashboard/summary` | Bearer token | Load counts by status, inbound email counts by status, and the 10 newest emails with their load reference and carrier name |

## Project structure

```text
loadpilot/
├── docker-compose.yml    Postgres service
├── .env.example          config template
├── db/init/              creates the test database on first start
├── backend/
│   ├── app/
│   │   ├── main.py       FastAPI app and health check
│   │   ├── agent/        AI email agent: prompt, tools, grounding, rate rules
│   │   ├── api/          routes
│   │   ├── core/         settings, database session, security
│   │   ├── models/       SQLAlchemy tables
│   │   └── schemas/      Pydantic request and response models
│   ├── alembic/          migrations
│   └── tests/            pytest suite
├── evals/                model comparison: sample emails, harness, results/
└── frontend/             Next.js broker workspace
    └── src/
        ├── app/          pages: /login, /dashboard, /emails, /loads, /carriers
        ├── components/   workspace UI
        └── lib/          API client (the only place that calls fetch) and types
```
