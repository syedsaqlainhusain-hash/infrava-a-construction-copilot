"""Settings loaded from the environment / .env file."""

from datetime import time
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")

    app_name: str = "Infrava"
    tagline: str = "Every site, under control."

    # Web app origins allowed to call this API (comma-separated in .env)
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    # Models (OpenAI-compatible endpoint: Groq today, self-hosted Qwen/vLLM later)
    groq_api_key: str = ""
    llm_base_url: str = "https://api.groq.com/openai/v1"
    # Routing wants the cheapest, fastest chat model available. Groq retired the
    # llama-3.1-8b-instant id, so the smallest model on the account is used.
    model_router: str = "openai/gpt-oss-20b"
    model_extractor: str = "openai/gpt-oss-20b"
    model_writer: str = "openai/gpt-oss-120b"
    model_reviewer: str = "openai/gpt-oss-120b"
    model_stt: str = "whisper-large-v3"

    # Data
    database_url: str = "postgresql://infrava:infrava@localhost:5432/infrava"
    # Where the tests run (they append _test). Set once DATABASE_URL is hosted:
    # tests only ever run against a database on this machine.
    test_database_url: str = ""
    # Connections each process may hold open. Supabase's session pooler allows
    # about 15 in all, shared by the API, the bot and any script.
    db_pool_size: int = 4
    valkey_url: str = "redis://localhost:6379/0"

    # Session tokens. No default: an empty secret disables sign-in rather than
    # signing tokens with a value that is identical in every deployment and
    # published in this repository.
    jwt_secret: str = ""
    jwt_minutes: int = 12 * 60

    # Clerk sign-in (email verification, password reset, two-step login).
    # Both keys set = on. The publishable key is the web app's, read under
    # either name so one .env serves both.
    clerk_secret_key: str = ""
    clerk_publishable_key: str = Field(
        default="",
        validation_alias=AliasChoices("CLERK_PUBLISHABLE_KEY", "NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY"),
    )
    # Infrava's own email + password sign-in. For development and tests;
    # set ALLOW_PASSWORD_LOGIN=false once everyone signs in with Clerk.
    allow_password_login: bool = True
    # A visitor who signs up with Clerk and has not been invited gets a demo
    # company of their own with sample data (app/demo.py). False: refused.
    demo_signup: bool = True
    demo_daily_model_calls: int = 40

    @property
    def clerk_enabled(self) -> bool:
        return bool(self.clerk_secret_key and self.clerk_publishable_key)

    # Where uploaded documents are kept. The database stores a path relative to
    # this directory, never an absolute one, so the whole store can be moved or
    # swapped for object storage later without rewriting every row.
    storage_dir: str = "./var/documents"

    # Semantic search: bge-m3, run locally (app/embeddings.py). Works once the
    # model is fetched (scripts/setup_embeddings.py) and the database has
    # pgvector; otherwise search uses full text only.
    semantic_search: bool = True
    embedding_model_dir: str = "./var/models/bge-m3"

    # WhatsApp Cloud API
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = "change-me"
    whatsapp_app_secret: str = ""
    whatsapp_api_version: str = "v21.0"
    whatsapp_api_base: str = "https://graph.facebook.com"

    # Telegram bot (from @BotFather). Run it with `python -m scripts.telegram_bot`.
    telegram_bot_token: str = ""
    telegram_api_base: str = "https://api.telegram.org"
    # Reminders the bot sends, in site time (app/reminders.py).
    remind_missing_at: time = time(17, 30)
    remind_approval_at: time = time(21, 0)

    # Email, for sending approved reports. Empty host = email is off, and an
    # approved report stays "approved" rather than pretending to be sent.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""  # defaults to smtp_user
    smtp_starttls: bool = True

    # Tracing (self-hosted Langfuse). All three set = on; otherwise off.
    langfuse_host: str = ""
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""

    @property
    def whatsapp_enabled(self) -> bool:
        return bool(self.whatsapp_token and self.whatsapp_phone_number_id)

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host)

    @property
    def langfuse_enabled(self) -> bool:
        return bool(self.langfuse_host and self.langfuse_public_key and self.langfuse_secret_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
