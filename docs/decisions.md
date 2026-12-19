# Decisions log

Decisions made while planning Infrava. **Where this file disagrees with `product-brief.md` or `mvp-blueprint.md`, this file wins** (those two were written first, as "Construction Copilot").

## 2026-12-11

### Name and positioning
- Product name: **Infrava**. Tagline: **Every site, under control.**
- First market: mid-size contractors, EPC firms, developers and QS firms in India.
- Wedge: "We stop material leakage on site, proven against your own BOQ" — plus cited answers from project documents and daily reports from WhatsApp.
- Avoid "AI operating system for construction" as the headline: a competitor (Powerplay) already uses it.

### MVP scope (changed from the blueprint)
- MVP agents: **Document Intelligence**, **Daily Site Report**, **Material Reconciliation**, plus the **Coordinator**.
- The blueprint's Agent 3 (RFIs and submittals) moves to a later phase. Its workflow and prompts in `mvp-blueprint.md` stay as the reference for when we build it.
- Later phases (from the founder's original plan): BOQ & cost intelligence (budget vs actual), quality & safety checklists, management intelligence, drawing comparison, computer vision, predictive delays, procurement recommendations.
- "Extract quantities" in v1 means **from BOQ spreadsheets only**. Quantity take-off from 2D drawings is out of scope.

### Material reconciliation method
- Theoretical consumption = work done (from daily reports) x consumption norm per activity.
- Actual consumption = opening stock + received - closing stock (or issued, when stock isn't counted).
- Variance beyond tolerance (default +/-3%) is flagged as excess (possible wastage) or shortfall (check measurement).
- Norms come from the company's mix designs, CPWD analysis of rates, or company standards — stored per project in `consumption_norms`. `EXAMPLE_NORMS` in code are placeholders only.
- Site data capture is essential: WhatsApp/voice updates, photos of delivery challans (OCR), daily material issue entries by the store keeper.

### Architecture rules (from review of the founder's plan)
- LangGraph supervisor/coordinator + specialist agents. Calculations, BOQ maths and analysis are **Python tools**, not agents.
- Validation is mostly code: every citation must match a retrieved chunk; every number is recomputed in code.
- Human approval (LangGraph interrupt) for outgoing reports, budget changes and procurement actions.

### Stack: open source first (replaces the blueprint's stack table)
| Layer | Choice |
| --- | --- |
| Backend | Python, FastAPI, Pydantic, LangGraph (LangChain only where useful) |
| LLMs | Groq API, OpenAI-compatible, behind `app/llm.py`: `openai/gpt-oss-20b` (routing -- `llama-3.1-8b-instant` was the original choice but Groq no longer serves it), `openai/gpt-oss-20b` (extraction), `openai/gpt-oss-120b` (writing, review). Qwen on Groq is preview-only, so not used in production. Later: self-hosted Qwen via vLLM by changing `LLM_BASE_URL` |
| Speech to text | Groq `whisper-large-v3`; benchmark against Sarvam on real Hindi/Hinglish site audio before the pilot |
| Vision (title blocks, site photos) | Self-hosted Qwen vision-language model (Groq doesn't document vision support) |
| Embeddings | bge-m3, self-hosted |
| Documents | pypdf, Docling (no PyMuPDF: AGPL) |
| Database | PostgreSQL 16 + pgvector (self-hosted or self-hosted Supabase) |
| Queue | Celery + Valkey (not Redis: licence) |
| Auth | Keycloak or Supabase Auth |
| Tracing | Langfuse, self-hosted (not LangSmith) |
| Frontend | Next.js, TypeScript, Tailwind, shadcn/ui |
| Hosting | Web app on Vercel; API and bot on Railway in Docker, Singapore (no India region). Move the API to a Mumbai host if customers need uploaded files kept in India. See `hosting.md` |

### API keys
- Required: `GROQ_API_KEY`, WhatsApp Cloud API token, email (SMTP) credentials.
- Everything else self-hosted, no keys.
- Never commit `.env`. If a paid LLM API is used for customer documents, use only tiers that don't train on inputs.

### Open questions
- Which 2-3 pilot customers, and their report template, BOQ and past WhatsApp exports.
- WhatsApp Business API vs own mobile app for site input.
- Pricing: per project, per site or per user.
- Hosting region and data-residency commitments.

## 2026-12-18

### Telegram before WhatsApp
- Meta blocked setting up the WhatsApp Business account, so the site channel for building, demos and the first pilot is a **Telegram bot**. It needs no business verification, costs nothing, and works without a public address.
- WhatsApp stays the goal for wider rollout, because that is what site teams already use. Its code is kept and shares the same conversation (`app/channels/conversation.py`), so switching it on later is configuration, not a rewrite.
- Unofficial WhatsApp libraries (Baileys, whatsapp-web.js) are ruled out: they break WhatsApp's terms and risk the number being banned.
- People are identified by the mobile number on their Infrava profile, on both channels.

### Clerk for sign-in
- People sign in with **Clerk** (the company already has an account): it verifies email addresses, resets passwords, limits guessing and offers two-step login, which we would otherwise build and maintain.
- Clerk proves *who* someone is; Infrava still decides *which company and projects* they belong to. It stays invite-only: an admin adds a person by email, and a Clerk account is linked to them only through a **verified** email. Anyone else gets "ask your admin".
- Infrava's own password login stays for development and tests, rate-limited, and is turned off in production with `ALLOW_PASSWORD_LOGIN=false`.
- Clerk is a hosted service (not open source); the dependency is kept small (`app/clerk.py`, standard JWTs) so it can be swapped for a self-hosted option later.

### Open sign-up gives a demo company
- Anyone can sign up (Clerk, verified email) to see Infrava. Someone a company has invited lands in that company; anyone else gets **their own demo company** with a filled-in sample project. Visitors never share a company, so nobody sees another visitor's entries.
- A demo company sends no email, cannot add people or phone numbers (so it cannot claim a real person's email or number), and has daily limits on model use, uploads and projects.
- If a company later invites someone who tried the demo, the invitation wins and their next sign-in lands in the real company.
- Turned off with `DEMO_SIGNUP=false`, which makes sign-in invite-only again.

## 2026-12-20

### Supabase for the database
- Hosted PostgreSQL on **Supabase, Mumbai (ap-south-1)**: data stays in India, pgvector is included, and it is plain Postgres, so moving to another host stays possible.
- Only the database is used. Sign-in stays with Clerk, and the web app talks to our API, never to Supabase directly.
- The app logs in as `infrava_app`, which cannot bypass row-level security. The admin password is used once to create that login and is not kept.
- Tests never run against it. They refuse any host that is not this machine.

### Embeddings run on our own server
- **bge-m3** through ONNX Runtime with 8-bit weights: no document text goes to an outside service, no cost per question, no PyTorch. About 570 MB on disk and a similar amount of memory.
- Word search stays the first leg. Vector results are merged by rank, and an exact mark such as B-412 still comes first.

### The PDF is the approved text
- The PDF is laid out from the text the approver read, not rebuilt from data, so it can never disagree with what was approved. This is why the blueprint's docxtpl and WeasyPrint are not used; **ReportLab** (BSD) is. A customer's own template is a later step.

### Reminders ask, never act
- Times follow the blueprint (5:30 pm and 9 pm). The wording is fixed, not written by a model. A report nobody approves stays unsent, however many reminders go out.
