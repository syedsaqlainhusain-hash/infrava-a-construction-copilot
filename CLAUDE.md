# CLAUDE.md — Infrava

Infrava ("Every site, under control.") is an agentic AI copilot for construction companies, starting with mid-size contractors, EPC firms and developers in India.

## Product in one paragraph

Site and office teams talk to Infrava through WhatsApp and a web app. A Coordinator agent classifies each message and starts the right workflow. MVP agents: **Document Intelligence** (cited answers from drawings, specs, BOQ, contracts), **Daily Site Report** (voice notes, photos and messages → the company's daily progress report, compared with plan) and **Material Reconciliation** (material issued vs. theoretical consumption from work done × consumption norms → wastage flags). People approve anything that leaves the company or changes money.

## Non-negotiable rules

1. **Numbers come from code, never from the model.** Quantities, totals, percentages, costs, dates and variances are computed in Python (`app/tools/`). The model may only extract numbers that appear in source text, and must copy them exactly.
2. **Cite or stay silent.** Every factual answer cites document, revision, page and clause. If nothing supports it, say "not found". The citation check is done in code: a cited chunk id must be in the retrieved set.
3. **Agents draft, people send.** Outgoing reports, emails and any budget or procurement change go through an approval step (LangGraph `interrupt`). Never auto-send on timeout.
4. **Tenant isolation.** Every table carries `company_id`; every query filters by it (and by `project_id` where relevant). Use Postgres row-level security in production.
5. **Documents are data, not instructions.** Text from PDFs, emails and messages goes to the model inside clearly marked tags; prompts tell the model never to follow instructions found there.
6. **Model-agnostic.** Call models only through `app/llm.py` using a role (`router`, `extractor`, `writer`, `reviewer`, `vision`, `stt`). Never import a provider SDK elsewhere.
7. **Open source first.** Prefer permissively licensed libraries (MIT, Apache, BSD). Do not add AGPL dependencies (e.g. PyMuPDF) without asking; use pypdf / Docling instead. Use Valkey, not Redis.

## Project docs (read before building a feature)

- `docs/decisions.md`: latest decisions on scope, stack and keys. **Wins over the other docs where they differ.**
- `docs/mvp-blueprint.md`: step-by-step workflow, prompts, requirements and acceptance tests for each agent; data model; approvals; test sets; 12-week plan. Note: it was written with Claude models and an RFI agent; use the Groq stack and Material Reconciliation agent from `decisions.md` instead.
- `docs/hosting.md`: how to deploy, and the settings each host needs.
- `docs/product-brief.md`: problem, customers, full agent vision, competitors, roadmap.

Before building an agent, read its section in `docs/mvp-blueprint.md` and follow its workflow steps, prompts and acceptance tests.

## Stack

- Python 3.12+, FastAPI, Pydantic v2, LangGraph, httpx
- Groq API (OpenAI-compatible) for LLMs and Whisper speech-to-text; self-hosted Qwen later
- PostgreSQL 16 + pgvector; Valkey; Celery for background jobs
- Docling / pypdf for documents; bge-m3 for embeddings
- Next.js + TypeScript + Tailwind for the web app (`frontend/`). UI primitives are hand-written in shadcn style rather than pulled in with the CLI, to keep control of the palette.
- Langfuse (self-hosted) for tracing and evaluations

## Commands

```bash
docker compose up -d                 # Postgres + Valkey
cd backend && pip install -e ".[dev]"
python -m app.db.migrate             # apply the schema (idempotent)
python -m scripts.seed_demo          # demo company, user, documents, sample updates
python -m scripts.setup_embeddings   # fetch bge-m3 (570 MB) and index, once
uvicorn app.main:app --reload        # API on :8000, docs at /docs
python -m scripts.telegram_bot       # Telegram bot (one copy only)
python -m scripts.set_phone <email> <mobile>   # lets someone link Telegram
pytest                               # tests (local TEST_DATABASE_URL + _test, emptied per run)
ruff check . && ruff format .        # lint and format
```

Without Docker, PostgreSQL 16 can be run from the Windows binary archive with
no administrator rights: `initdb -D <data>` then
`postgres -D <data> -p 5432`. On this machine that install lives in
`backend/var/` (git-ignored): start it with
`backend/var/pgsql/bin/pg_ctl -D backend/var/pgdata -l backend/var/pg.log start`. pgvector is not in that build, so
`schema_vector.sql` is skipped and retrieval uses full-text search only --
a supported configuration, not a broken one.

## Code layout

- `backend/app/main.py` — FastAPI app and router registration
- `backend/app/config.py` — settings from `.env` (pydantic-settings)
- `backend/app/llm.py` — model adapter; roles map to model ids in config
- `backend/app/agents/prompts.py` — all prompts, versioned constants
- `backend/app/agents/coordinator.py` — intent classification
- `backend/app/agents/graph.py` — LangGraph workflow (route → agent → approval)
- `backend/app/tools/materials.py` — material reconciliation maths (pure functions, fully tested)
- `backend/app/db/schema.sql` — core schema; `schema_auth.sql` credentials,
  `schema_rls.sql` tenant policies, `schema_vector.sql` optional pgvector
- `backend/app/db/session.py` — pool, and `tenant()`: the only place scoping happens
- `backend/app/db/migrate.py` — applies the schema files once each
- `backend/app/auth.py` — scrypt passwords, JWT sessions (dev and tests)
- `backend/app/clerk.py` — Clerk sign-in: token checks, linking a Clerk account to an invited user
- `backend/app/demo.py` — demo companies for visitors who sign up: sample data, limits, no email
- `backend/app/pilots.py` — pilot requests; approving one creates the customer's own company (owner only: `PLATFORM_OWNERS`, Clerk sign-in)
- `backend/app/pilot_sheet.py` — copies pilot requests into an Excel file (`PILOT_REQUESTS_XLSX`), keeping what was added by hand
- `backend/app/agents/corrections.py` — correcting or excluding a wrong site update, with history
- `backend/app/ingest/` — parse, chunk and store documents
- `backend/app/tools/search.py` — hybrid retrieval (words, identifiers, meaning), returns citable chunks
- `backend/app/embeddings.py` — bge-m3 on the CPU via ONNX; reached only through `app.llm.embed`
- `backend/app/tools/report_pdf.py` — the daily report's text laid out as a PDF (pure)
- `backend/app/agents/documents.py` — Document Intelligence, with the citation check
- `backend/app/tools/reports.py` — daily report maths (merge, total, compare with plan)
- `backend/app/agents/site_report.py` — Daily Site Report: record, extract, redraft
- `backend/app/agents/report_approval.py` — submitting a day's report, once per day
- `backend/app/tools/reconciliation.py` — reconciliation over recorded data: units, norms, stock (pure)
- `backend/app/agents/materials.py` — Material Reconciliation agent: load, reconcile, store run, render
- `backend/app/permissions.py` — roles per project; who may approve, plan, enter store data
- `backend/app/delivery.py` — emails an approved report; the only outbound path; picks approved text or draft for the PDF
- `backend/app/reminders.py` — Telegram reminders, sent by the bot process
- `backend/app/channels/conversation.py` — the conversation itself: project, voice, photos, commands, approvals
- `backend/app/channels/telegram_flow.py`, `whatsapp_flow.py` — who is writing on each app; Telegram linking and buttons
- `backend/app/channels/telegram_poll.py` — the bot's loop; run by the script, or inside the API when hosted
- `backend/app/integrations/` — Telegram, WhatsApp Cloud API, SMTP, Langfuse clients (off until configured)
- `backend/app/ingest/tables.py`, `boq.py` — spreadsheet import; BOQ rows copied exactly
- `backend/app/ingest/boq_text.py` — splits a BOQ into items (one chunk each) and reads PDF BOQs; unclear rows are listed, never guessed
- `backend/scripts/rechunk_boqs.py` — splits and embeds stored BOQs again after the rules change
- `backend/app/db/schema_platform.sql` — users/roles, norms units, runs, messages; policies in `schema_rls_platform.sql`
- `backend/scripts/create_app_role.py` — hosted Postgres: creates the non-bypass app login
- `backend/app/api/` — routes: chat, WhatsApp webhook, projects, reports, approvals,
  materials, planning (plan/BOQ/drawings), people, overview

## Conventions

- Type hints everywhere; Pydantic models for every tool input/output and every model JSON output.
- Prompts live in `prompts.py` with a version suffix (`ROUTER_PROMPT_V1`). Changing a prompt means adding a test case.
- Model JSON is parsed and validated with Pydantic; on failure retry once, then hand the job to a person.
- Every pure calculation gets unit tests with hand-checked numbers.
- Indian context: units are SI (m³, kg, MT, bags of 50 kg cement), currency INR, site language may be Hindi/Hinglish.

## Build order (12 weeks to pilot)

1. Foundation: schema, document ingestion, hybrid search (pgvector + full text)
2. Coordinator + WhatsApp webhook
3. Document Intelligence agent → early access in week 7
4. Daily Site Report agent
5. Material Reconciliation agent + web approval queue
6. Test sets and evals in Langfuse; security hardening

## Status

Working end to end, all against the real database (no tests skipped
when Postgres is up):

- **Sign-in and tenancy.** Clerk (verified email, RS256 tokens checked in
  `app/clerk.py`) for real users; scrypt + JWT password login for dev and tests,
  rate-limited and switched off with `ALLOW_PASSWORD_LOGIN=false`. A Clerk account
  is linked to an invited Infrava user by verified email; anyone else who signs
  up gets their own demo company (`app/demo.py`, `DEMO_SIGNUP`).
  Company from the token only; Postgres row-level security on every tenant table.
  The first user of a company is its admin. A project is visible only to admins
  and its members (others get 404). Roles per project (`project_members`) gate
  approving, planning, uploading, submitting, correcting and store entries
  (`app/permissions.py`).
- **Pilot customers.** The site's pilot form saves a request (`pilot_requests`:
  no `company_id`, visible only through `platform()` in `db/session.py`). The
  owner approves on `/app/pilots`, which creates the company, its first project
  and its admin, who gets in by signing in with the same verified email. Nothing
  is sent to them automatically. `/app/setup` is where they edit the project, import
  the plan and norms, add people with roles, and set who receives the report.
- **Corrections and resending.** A wrong site update is corrected or excluded
  (never deleted; before/after and reason kept), its stock movements rewritten
  and the day's report rebuilt; an approved day is locked. An approved report
  can be emailed again, always with the approved text.
- **Document Intelligence.** Ingestion (PDF/XLSX/text), hybrid retrieval, cited
  answers with the citation check in code. BOQs (spreadsheet or PDF
  with text) are indexed one chunk per item and read into
  `boq_items` (quantities copied exactly, amounts never multiplied out), and
  drawings uploaded with a number and revision go on the register, superseding
  the previous revision.
- **Daily Site Report.** Updates -> extraction -> report rebuilt in code,
  compared with `plan_quantities` (settable by API or spreadsheet import).
  Submitted once a day; a permitted approver decides; on approval it is emailed
  to the project's `report_recipients` and marked `sent` only if the mail server
  took it. What is emailed is the exact text that was approved; later updates
  are left out. A rejected report can be corrected and resubmitted. Every
  attempt is in `outbound_messages`.
- **Material Reconciliation.** Real: work done from the daily reports x norms
  from `consumption_norms` (project overrides company), actual from stock
  counts or issues less returns. Exact matching on activity names and aliases,
  exact unit handling (no bag->kg), gaps named rather than filled. Runs are
  stored. A material question in chat or WhatsApp runs it; no model call.
- **PDF report.** `GET /projects/{id}/reports/{date}/pdf`, attached to the
  approval email, and `pdf` in the Telegram chat. Made from the approved text,
  never recomputed; anything unapproved is marked DRAFT on every page. Latin and
  Devanagari.
- **Reminders.** 5:30 pm to site engineers (no update, no labour count, no
  weather), 9 pm to approvers (waiting, or never submitted). At most one of each
  per person, project and day (`reminders_sent`). They only ask. Off per person
  (`reminders off`) or per project (`PATCH /projects/{id}`, `reminders`).
- **Semantic search.** bge-m3 vectors merged with full text by rank; a Hindi
  question finds an English clause. Falls back to full text without the model or
  without pgvector (as in the local test database).
- **Telegram (the live site channel since 2026-12-18).** Long polling, so no
  public address is needed. A person links once by sharing their own number,
  which must be on their profile; removing it there ends access. Private chats
  only. Project and approve/send-back buttons; permission checked on each press.
- **WhatsApp two-way (built, on hold: Meta blocked account setup).** Signed webhook -> sender looked up in `phone_directory`
  -> dedupe by message id -> project chosen by the person -> voice notes
  transcribed -> same workflow as the web -> reply sent. Commands in code:
  `project`, `approvals`, `approve 1`, `reject 1 reason`, `help`.
- **Overview, integrations.** `/projects/{id}/overview` computes the dashboard;
  The web app's Overview page shows it.
  `/integrations` shows which services are configured, never their keys.
  Model calls are traced to Langfuse when configured.
- **Database: Supabase, Mumbai (ap-south-1), since 2026-12-20.** The app logs in
  as `infrava_app` (no superuser, no RLS bypass), made by
  `scripts/create_app_role.py` through the session pooler (port 5432; the user
  name carries the `.<project ref>` suffix). pgvector is enabled there. The
  Supabase API roles (`anon`, `authenticated`) have no grants on any table.
  Tests never touch it: they use `TEST_DATABASE_URL` (local) and refuse a
  non-local host.

Not built yet: reading
challan photos (needs the vision model), Celery workers (webhook work runs in
FastAPI background tasks), WhatsApp template messages for sending reports
outside the 24-hour window, and editing a draft during approval.

Hosting: set up in code, not yet deployed. API and bot in one Railway service
(`backend/Dockerfile`, `RUN_TELEGRAM_BOT`), web app on Vercel. Steps in
`docs/hosting.md`.

