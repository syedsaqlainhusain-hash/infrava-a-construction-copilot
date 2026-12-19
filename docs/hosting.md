# Hosting

| Part | Where | Why |
| --- | --- | --- |
| Web app (`frontend/`) | Vercel | Static pages; Vercel builds them from GitHub |
| API and Telegram bot (`backend/`) | Railway, one service, Singapore | The bot must always be on, and both need the search model and the uploaded files |
| Database | Supabase, Mumbai | Already live |

The API and the bot share one process (`RUN_TELEGRAM_BOT=true`): a photo the bot
saves must be on the disk the API serves it from, and the search model is
loaded once. Never run more than one copy: Telegram allows one listener per
bot. That means one replica, and no bot on a laptop with the same token.

The process uses about 1 GB of memory, 1.2 GB at its peak, so it does not fit
Railway's Free (0.5 GB) or Trial (1 GB) plan. `SEMANTIC_SEARCH=false` uses far
less; search then goes by words only.

## 1. API and bot on Railway

1. New project, from the GitHub repository.
2. In the service's settings:
   - Root directory: `/backend` (the `Dockerfile` there is picked up)
   - Region: Singapore (Railway has none in India)
   - Pre-deploy command: `python -m app.db.migrate`
   - Health check path: `/health`
   - Replicas: 1
3. Add a volume mounted at `/data`. Uploaded files go there; without it they are
   lost on every deploy.
4. Variables (type secrets into Railway, nowhere else):

   | Name | Value |
   | --- | --- |
   | `DATABASE_URL` | as in the root `.env` (Supabase) |
   | `GROQ_API_KEY` | as in `.env` |
   | `CLERK_SECRET_KEY` | as in `.env` |
   | `CLERK_PUBLISHABLE_KEY` | the `pk_...` key |
   | `TELEGRAM_BOT_TOKEN` | as in `.env` |
   | `PLATFORM_OWNERS` | emails that may approve pilot requests |
   | `RUN_TELEGRAM_BOT` | `true` |
   | `ALLOW_PASSWORD_LOGIN` | `false` (the demo password is in this repository) |
   | `CLIENT_IP_HEADER` | `x-real-ip` |
   | `CORS_ORIGINS` | the web app's address, e.g. `https://infrava.vercel.app`, no slash at the end |

   Leave out `STORAGE_DIR` and `EMBEDDING_MODEL_DIR`: the image sets them.
   `PILOT_REQUESTS_XLSX` is for a file on your own computer; when hosted,
   download the Excel file from the Pilot requests page.
5. Stop the bot on your laptop, then deploy.
6. Under Networking, generate a public domain.

## 2. Web app on Vercel

1. New project, from the same repository. Root directory: `frontend`.
2. Variables, for Production. They are built into the pages, so a change needs
   a new deploy:

   | Name | Value |
   | --- | --- |
   | `NEXT_PUBLIC_API_URL` | the Railway address, with `https://`, no slash at the end |
   | `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | the `pk_...` key |

   Do not add `CLERK_SECRET_KEY`: the web app does not use it.
3. Deploy, then put the address Vercel gives you into `CORS_ORIGINS` on Railway.
   Sign-in is refused from any address not listed there.

## 3. Check it

- `https://<railway address>/health` answers `ok`.
- The badge in the web app says "Connected", and signing in works.
- A Telegram message is answered, and a photo sent there opens in Daily reports.
- Limits count each visitor, not everyone together: send `POST /auth/login`
  with a made-up `X-Real-IP` and check that Railway replaces it.

## Before real customers

- Clerk's test keys (`pk_test_`) are for development. Live keys need a domain
  you own.
- Vercel's free plan is for personal, non-commercial use.
- Uploaded files are stored in Singapore, not India. The database is in Mumbai.
- Back up the volume; the database backup does not include it.
