"""Prepare a hosted PostgreSQL (Supabase, RDS, Neon) for Infrava.

    python -m scripts.create_app_role "<admin connection string>"

Why this exists: the admin login a hosted database gives you (Supabase's
`postgres`, for example) can usually bypass row-level security. If the app
connected with it, tenant isolation (CLAUDE.md rule 4) would rest on every
query remembering its WHERE clause again. So the app gets its own login:

* `infrava_app`, LOGIN, NOSUPERUSER, NOBYPASSRLS;
* allowed to create tables in `public`, so it owns the tables it migrates --
  and the policies use FORCE, so even the owner is bound by them;
* pgvector enabled by the admin, since creating extensions needs more rights.

The admin connection string is used once, for this, and is not stored. The
script prints the DATABASE_URL to put in .env; then run
`python -m app.db.migrate` and `python -m scripts.seed_demo` as usual.

For Supabase use the *session* pooler or direct connection string (port
5432), not the transaction pooler (6543): migrations and the workflow
checkpointer need session features.
"""

from __future__ import annotations

import secrets
import sys
from urllib.parse import quote, urlparse, urlunparse

import psycopg
from psycopg import sql

ROLE = "infrava_app"


def main(admin_url: str) -> None:
    password = secrets.token_urlsafe(24)
    with psycopg.connect(admin_url, autocommit=True, connect_timeout=15) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone()
        verb = "ALTER" if exists else "CREATE"
        conn.execute(
            sql.SQL("{} ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS NOCREATEROLE").format(
                sql.SQL(verb), sql.Identifier(ROLE), sql.Literal(password)
            )
        )
        db = conn.execute("SELECT current_database()").fetchone()[0]
        conn.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(db), sql.Identifier(ROLE)
            )
        )
        conn.execute(
            sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(ROLE))
        )
        available = conn.execute(
            "SELECT 1 FROM pg_available_extensions WHERE name = 'vector'"
        ).fetchone()
        if available:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        bypass = conn.execute(
            "SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname = %s", (ROLE,)
        ).fetchone()[0]

    if bypass:
        sys.exit(f"{ROLE} can still bypass row-level security; refusing to continue.")

    u = urlparse(admin_url)
    host = u.hostname or "localhost"
    netloc = f"{ROLE}:{quote(password, safe='')}@{host}" + (f":{u.port}" if u.port else "")
    app_url = urlunparse((u.scheme, netloc, u.path, "", u.query, ""))

    print(f"{'Updated' if exists else 'Created'} role {ROLE} (no superuser, no RLS bypass).")
    print("pgvector:", "enabled" if available else "not available (full-text search only)")
    print()
    print("Put this line in .env (it contains the new password; it is not saved anywhere else):")
    print(f"DATABASE_URL={app_url}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
