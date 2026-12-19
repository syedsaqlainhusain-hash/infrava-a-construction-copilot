"""Test setup: run every database test against a throwaway database.

Tests used to run against the development database. They passed once and then
failed on the second run, because rows from the first were still there and the
fixed e-mail addresses collided. Making the test data unique would have hidden
that rather than fixed it: tests that share a database with real work can
corrupt it, and tests whose result depends on what ran before them are not
tests.

So the suite gets its own database -- the configured one with `_test`
appended -- created on demand, migrated, and emptied at the start of every
run. DATABASE_URL is redirected here, before any application module is
imported, so no test can reach the real database by accident.
"""

from __future__ import annotations

import os

import psycopg
import pytest

# Tests must never message a real person, whatever is in the developer's .env.
for _name in (
    "TELEGRAM_BOT_TOKEN",
    "WHATSAPP_TOKEN",
    "SMTP_HOST",
    "LANGFUSE_HOST",
    "CLERK_SECRET_KEY",
    "NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY",
    "PLATFORM_OWNERS",
    "PILOT_REQUESTS_XLSX",
):
    os.environ[_name] = ""
# Results must not depend on whether a 570 MB model happens to be on this machine.
os.environ["SEMANTIC_SEARCH"] = "false"

from app.config import get_settings


def _redirect_to_test_database() -> str | None:
    """Point DATABASE_URL at <database>_test. Returns the admin URL, or None.

    TEST_DATABASE_URL, when set, is the base instead of DATABASE_URL: once the
    app's own database is hosted (Supabase), tests keep running on the local
    server. And whatever the base, the suite only ever touches a database on
    this machine -- it creates and empties databases, which must never happen
    to a hosted one.
    """
    from urllib.parse import urlparse

    settings = get_settings()
    base_url = settings.test_database_url or settings.database_url
    host = urlparse(base_url).hostname or "localhost"
    if host not in ("localhost", "127.0.0.1", "::1"):
        raise pytest.UsageError(
            f"Tests only run against a local database, and {host} is not one. "
            "Set TEST_DATABASE_URL in .env to the local server, e.g. "
            "postgresql://infrava:infrava@localhost:5432/infrava"
        )
    if base_url.endswith("_test"):
        os.environ["DATABASE_URL"] = base_url
        get_settings.cache_clear()
        return None  # Already a test database; leave it alone.

    base, _, name = base_url.rpartition("/")
    if not base or not name:
        return None
    test_url = f"{base}/{name}_test"

    os.environ["DATABASE_URL"] = test_url
    # The settings object is cached, so it has to be rebuilt to see the change.
    get_settings.cache_clear()
    assert get_settings().database_url == test_url
    return base_url


_ADMIN_URL = _redirect_to_test_database()


def _ensure_database() -> bool:
    """Create the test database if it is missing. False if unreachable."""
    if _ADMIN_URL is None:
        return True
    target = get_settings().database_url.rsplit("/", 1)[-1]
    try:
        with psycopg.connect(_ADMIN_URL, autocommit=True, connect_timeout=5) as conn:
            exists = conn.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (target,)
            ).fetchone()
            if not exists:
                # The name comes from our own configuration, not from input,
                # and CREATE DATABASE takes no parameters.
                conn.execute(f'CREATE DATABASE "{target}"')
    except psycopg.Error:
        return False
    return True


def _empty_every_table() -> None:
    """Truncate all application tables, so each run starts from nothing."""
    from app.db.session import connection

    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT tablename FROM pg_tables"
            " WHERE schemaname = 'public' AND tablename <> 'schema_migrations'"
        )
        tables = [r["tablename"] for r in cur.fetchall()]
        if tables:
            names = ", ".join(f'"{t}"' for t in tables)
            # CASCADE because of the foreign keys between them; RESTART
            # IDENTITY so sequence-backed ids do not drift run to run.
            cur.execute(f"TRUNCATE {names} RESTART IDENTITY CASCADE")


def _prepare() -> None:
    """Create, migrate and empty the test database.

    Done at import time, not in a fixture: test modules decide whether to skip
    by calling database_ready() while pytest is collecting them, which happens
    before any fixture runs. A fixture here would leave every database test
    skipped on the first run, when the test database does not exist yet.
    """
    if not _ensure_database():
        return  # No database: the tests that need one skip themselves.

    from app.db.migrate import run_migrations
    from app.db.session import database_ready

    if not database_ready():
        return
    run_migrations()
    _empty_every_table()


_prepare()


@pytest.fixture(scope="session", autouse=True)
def _close_pool_at_end():
    yield
    from app.agents.graph import close_checkpointer
    from app.db.session import close_pool

    close_checkpointer()
    close_pool()
