"""Apply the SQL schema files, once each, in order.

Run it with:

    python -m app.db.migrate

Each file is applied inside one transaction and then recorded in
`schema_migrations`, so running this twice is a no-op and a file that fails
half way leaves nothing behind.

`schema_vector.sql` is skipped where pgvector is not installed. That is a
supported configuration, not a broken one: retrieval falls back to full-text
search until the extension is available.
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.db.session import close_pool, connection

log = logging.getLogger(__name__)

SQL_DIR = Path(__file__).parent

# Order matters: tables, then the optional vector column, then the policies
# that protect them.
CORE = [
    "schema.sql",
    "schema_auth.sql",
    "schema_approvals.sql",
    "schema_reports.sql",
    "schema_platform.sql",
    "schema_telegram.sql",
    "schema_access.sql",
    "schema_demo.sql",
    "schema_reminders.sql",
    "schema_pilots.sql",
]
OPTIONAL_VECTOR = "schema_vector.sql"
# schema_rls.sql defines current_company(); later policy files rely on it.
POLICIES = [
    "schema_rls.sql",
    "schema_rls_platform.sql",
    "schema_rls_access.sql",
    "schema_rls_demo.sql",
    "schema_rls_reminders.sql",
    "schema_rls_pilots.sql",
]

_TRACKING_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    filename   text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
)
"""


def pgvector_available(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        return cur.fetchone() is not None


def _applied(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT filename FROM schema_migrations")
        return {row["filename"] for row in cur.fetchall()}


def run_migrations() -> list[str]:
    """Apply any schema file not yet applied. Returns the names applied now."""
    applied_now: list[str] = []

    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute(_TRACKING_TABLE)
        conn.commit()

        planned = list(CORE)
        if pgvector_available(conn):
            planned.append(OPTIONAL_VECTOR)
        else:
            log.warning(
                "pgvector is not installed: skipping %s. Search will use full "
                "text only until the extension is available.",
                OPTIONAL_VECTOR,
            )
        planned += POLICIES

        already = _applied(conn)
        for filename in planned:
            if filename in already:
                continue
            sql = (SQL_DIR / filename).read_text(encoding="utf-8")
            with conn.cursor() as cur:
                cur.execute(sql)
                cur.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (filename,))
            conn.commit()
            applied_now.append(filename)
            log.info("applied %s", filename)

    return applied_now


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        names = run_migrations()
        print(f"applied: {', '.join(names)}" if names else "nothing to apply; schema is current")
    finally:
        # Without this the pool's worker threads outlive the script and psycopg
        # complains on the way out.
        close_pool()
