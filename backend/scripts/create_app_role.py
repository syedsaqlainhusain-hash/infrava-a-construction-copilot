"""Prepare a hosted PostgreSQL (Supabase, RDS, Neon) for Infrava.

    python -m scripts.create_app_role "postgresql://postgres.<project>:[YOUR-PASSWORD]@<pooler host>:5432/postgres"

It asks for the admin connection string (hidden as you paste it), creates
the app's own login, and writes the app's DATABASE_URL into the root .env.
Neither the admin string nor the new password is shown or stored anywhere
else, and nothing goes into your terminal history.

Why this exists: the admin login a hosted database gives you (Supabase's
`postgres`, for example) can usually bypass row-level security. If the app
connected with it, tenant isolation (CLAUDE.md rule 4) would rest on every
query remembering its WHERE clause again. So the app gets its own login:

* `infrava_app`, LOGIN, NOSUPERUSER, NOBYPASSRLS;
* allowed to create tables in `public`, so it owns the tables it migrates --
  and the policies use FORCE, so even the owner is bound by them;
* pgvector enabled by the admin, since creating extensions needs more rights.

For Supabase use the **session pooler** string (port 5432), not the
transaction pooler (6543): migrations and the workflow checkpointer need
session features. Through the pooler the user name carries the project id
(`postgres.abcd1234`), and the app's login gets the same suffix.

The previous DATABASE_URL, if it was a local database, is kept as
TEST_DATABASE_URL, so the tests keep running on this machine.

Then run `python -m app.db.migrate` and `python -m scripts.seed_demo`.
"""

from __future__ import annotations

import getpass
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, urlparse, urlunparse

import psycopg
from psycopg import sql

ROLE = "infrava_app"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def app_url(admin_url: str, password: str) -> str:
    """The app's connection string: same server, the app's own login."""
    u = urlparse(admin_url)
    admin_user = u.username or ""
    # Supabase's pooler routes by the suffix: postgres.<project> -> infrava_app.<project>
    suffix = admin_user.split(".", 1)[1] if "." in admin_user else ""
    user = f"{ROLE}.{suffix}" if suffix else ROLE
    host = u.hostname or "localhost"
    if ":" in host:
        host = f"[{host}]"
    netloc = f"{user}:{quote(password, safe='')}@{host}" + (f":{u.port}" if u.port else "")
    query = u.query
    if host.strip("[]") not in LOCAL_HOSTS and "sslmode=" not in query:
        query = "&".join(q for q in (query, "sslmode=require") if q)
    return urlunparse((u.scheme, netloc, u.path or "/postgres", "", query, ""))


def create_role(admin_url: str) -> tuple[str, bool, bool]:
    """Create or reset the app login. Returns (password, existed, pgvector)."""
    password = secrets.token_urlsafe(24)
    with psycopg.connect(admin_url, autocommit=True, connect_timeout=15) as conn:
        exists = bool(conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone())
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
        vector = bool(
            conn.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'").fetchone()
        )
        if vector:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        bypass = conn.execute(
            "SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname = %s", (ROLE,)
        ).fetchone()[0]
    if bypass:
        sys.exit(f"{ROLE} can still bypass row-level security; refusing to continue.")
    return password, exists, vector


def write_env(database_url: str) -> str | None:
    """Put DATABASE_URL in .env. Returns the kept local URL, if one was kept."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    old = next((ln.split("=", 1)[1].strip() for ln in lines if ln.startswith("DATABASE_URL=")), "")
    has_test = any(ln.startswith("TEST_DATABASE_URL=") for ln in lines)
    kept = None
    out = []
    for ln in lines:
        if ln.startswith("DATABASE_URL="):
            out.append(f"DATABASE_URL={database_url}")
            if old and not has_test and (urlparse(old).hostname or "") in LOCAL_HOSTS:
                out.append(f"TEST_DATABASE_URL={old}")
                kept = old
        else:
            out.append(ln)
    if not old:
        out.append(f"DATABASE_URL={database_url}")
    ENV_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")
    return kept


PLACEHOLDER = re.compile(r":\[YOUR[-_A-Z]*PASSWORD\]@", re.IGNORECASE)


ENV_PASSWORD = "SUPABASE_DB_PASSWORD"


def _password_from_env() -> str:
    """A one-time SUPABASE_DB_PASSWORD line in .env, if someone left one there.

    It lets the admin password be handed over without typing it at a prompt;
    `forget_env_password` deletes the line once the app login is saved.
    """
    if not ENV_FILE.exists():
        return ""
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{ENV_PASSWORD}="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def forget_env_password() -> bool:
    if not ENV_FILE.exists():
        return False
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    kept = [ln for ln in lines if not ln.startswith(f"{ENV_PASSWORD}=")]
    if len(kept) == len(lines):
        return False
    ENV_FILE.write_text("\n".join(kept) + "\n", encoding="utf-8")
    return True


def with_password(url: str) -> str:
    """Fill in the password if the string has Supabase's placeholder or none.

    The password is asked for hidden and URL-encoded, so symbols in it are fine.
    """
    url = PLACEHOLDER.sub("@", url)
    u = urlparse(url)
    if u.password:
        return url
    password = _password_from_env() or getpass.getpass(
        "Database password (it will not be shown), then press Enter: "
    )
    if not password:
        sys.exit("No password given.")
    host = u.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    netloc = f"{u.username}:{quote(password, safe='')}@{host}" + (f":{u.port}" if u.port else "")
    return urlunparse((u.scheme, netloc, u.path, "", u.query, ""))


def main() -> None:
    # The string without its password is not secret and may be given on the
    # command line: python -m scripts.create_app_role "postgresql://...:[YOUR-PASSWORD]@..."
    # Supabase's "[YOUR-PASSWORD]" is dropped before parsing: the brackets
    # are not valid in an address, and the password is asked for separately.
    given = PLACEHOLDER.sub("@", sys.argv[1].strip()) if len(sys.argv) > 1 else ""
    if given and urlparse(given).password:
        sys.exit(
            "Don't put the password on the command line (it stays in your terminal history). "
            "Give the string with [YOUR-PASSWORD] in it, and type the password when asked."
        )
    admin_url = (
        given
        or getpass.getpass(
            "Paste the Supabase *session pooler* connection string (it will not be shown), "
            "then press Enter: "
        ).strip()
    )
    admin_url = PLACEHOLDER.sub("@", admin_url)
    u = urlparse(admin_url)
    if u.scheme not in ("postgres", "postgresql") or not u.hostname or not u.username:
        sys.exit("That is not a connection string (it should start with postgresql://).")
    admin_url = with_password(admin_url)
    u = urlparse(admin_url)
    if u.port == 6543:
        sys.exit("That is the transaction pooler (port 6543). Use the session pooler (5432).")

    try:
        password, existed, vector = create_role(admin_url)
    except psycopg.OperationalError as exc:
        first = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        sys.exit(f"Could not connect: {first}")
    url = app_url(admin_url, password)

    # Prove the new login works before touching .env.
    with psycopg.connect(url, connect_timeout=15) as conn:
        who = conn.execute("SELECT current_user").fetchone()[0]
    kept = write_env(url)
    if forget_env_password():
        print(f"Removed {ENV_PASSWORD} from .env: the admin password is not kept.")

    print(
        f"{'Reset' if existed else 'Created'} the app login {who} "
        "(no superuser, cannot bypass row-level security)."
    )
    print("pgvector:", "enabled" if vector else "not available (full-text search only)")
    print(f"Saved DATABASE_URL in {ENV_FILE} (host {u.hostname}; password not shown).")
    if kept:
        print("Kept your local database as TEST_DATABASE_URL, so tests stay on this machine.")
    print("Next: python -m app.db.migrate   then   python -m scripts.seed_demo")


if __name__ == "__main__":
    main()
