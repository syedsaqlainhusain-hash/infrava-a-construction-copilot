# Infrava

**Every site, under control.**

Infrava is an agentic AI copilot for construction companies. A team of AI agents reads your drawings, BOQs and specs, turns site WhatsApp messages into daily progress reports, and catches material losses before they eat your margin — while your engineers approve every decision that matters.

## What it does (MVP)

| Agent | What it does |
| --- | --- |
| **Document Intelligence** | Answers questions from drawings, specs, BOQs and contracts, citing document, revision, page and clause |
| **Daily Site Report** | Turns voice notes, photos and messages from site into the company's daily progress report, compared with plan |
| **Material Reconciliation** | Compares material issued (cement, steel, sand, aggregate) with what the work done should have consumed, and flags unusual wastage |

Around the agents:

- **Approvals** on the web or by a button in Telegram. The approved report is emailed as text and PDF.
- **Reminders** at 5:30 pm for a missing labour count or weather, and at 9 pm for a report nobody has approved.
- **Search by meaning**, so a question in Hindi finds a clause written in English.
- **Corrections** that keep the original entry, the change and the reason.

A **Coordinator** routes every incoming message to the right agent. Agents draft; people approve. All quantities and costs are calculated in Python, never by the language model.

## Stack (open-source first)

- **Backend:** Python 3.12+, FastAPI, LangGraph
- **Models:** Groq API (`gpt-oss-120b`, `gpt-oss-20b`, `whisper-large-v3`), behind one adapter so models can be swapped for self-hosted Qwen later
- **Data:** PostgreSQL 16 + pgvector (Supabase, Mumbai) with row-level security per company
- **Documents:** pypdf, openpyxl, and bge-m3 embeddings run locally through ONNX Runtime
- **Reports:** ReportLab, with Noto Sans for English and Hindi
- **Site channel:** Telegram bot (WhatsApp is built and waiting for account approval)
- **Sign-in:** Clerk
- **Frontend:** Next.js, TypeScript, Tailwind, shadcn-style components (in `frontend/`)
- **Tracing:** Langfuse (self-hosted)

## Quick start

```bash
# 1. Start Postgres (with pgvector) and Valkey
docker compose up -d

# 2. Backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev,semantic]"
cp ../.env.example ../.env   # then fill in GROQ_API_KEY and JWT_SECRET
python -m app.db.migrate     # apply the schema (safe to re-run)
python -m scripts.seed_demo  # demo company, documents and sample updates
python -m scripts.setup_embeddings   # optional: search by meaning (570 MB, once)
uvicorn app.main:app --reload

# 3. Telegram bot (optional, one copy only; needs TELEGRAM_BOT_TOKEN)
python -m scripts.telegram_bot

# 4. Web app
cd ../frontend
npm install
cp .env.local.example .env.local
npm run dev

# 5. Tests (they use a local database of their own)
cd ../backend && pytest
```

Open http://localhost:3000 for the web app and http://localhost:8000/docs for the API.

To put it online, see [docs/hosting.md](docs/hosting.md).

## On Telegram

Link once by sharing your own number, which must be on your Infrava profile. Then send text, voice notes or photos, or:

| Send | To |
| --- | --- |
| `project` | see or change your project |
| `approvals` | read what is waiting and approve it or send it back |
| `pdf` | get the latest daily report as a PDF |
| `reminders off` / `reminders on` | stop or start your reminders |
| `help` | see all of this |

## Project layout

```
infrava/
├── CLAUDE.md              # Context and rules for Claude Code
├── docker-compose.yml     # Postgres + pgvector, Valkey
├── .env.example           # All keys and settings
├── docs/                  # Product brief and architecture notes
├── backend/
│   ├── app/
│   │   ├── main.py        # FastAPI app
│   │   ├── config.py      # Settings from .env
│   │   ├── llm.py         # Model adapter (Groq today, Qwen later)
│   │   ├── embeddings.py  # bge-m3, run locally
│   │   ├── reminders.py   # Telegram reminders
│   │   ├── delivery.py    # Emails an approved report, nothing else
│   │   ├── api/           # Routes: projects, reports, approvals, materials, people
│   │   ├── agents/        # Coordinator, prompts, LangGraph workflow
│   │   ├── channels/      # The conversation on Telegram and WhatsApp
│   │   ├── ingest/        # Parse, chunk and store documents
│   │   ├── tools/         # Calculations, search and the PDF: no model
│   │   └── db/            # Schema, tenant policies, migrations
│   ├── scripts/           # Seeding, the bot, one-off setup
│   └── tests/
└── frontend/              # Next.js web app
```
