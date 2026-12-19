"""Database connections, and the single place tenant scoping is applied.

Two ways to get a connection, and the difference matters:

    with tenant(company_id) as conn:   # scoped: sees only that company's rows
    with connection() as conn:         # unscoped: sees nothing in RLS tables

`tenant()` is what request handling uses. It sets `app.company_id` for the
transaction, which is the value the row-level security policies in
schema_rls.sql compare against. Because the policies fail closed, a connection
from `connection()` matches no rows at all in any tenant table -- so forgetting
to scope a query is an empty result, never another contractor's data.

Keep that invariant: never add a tenant filter by hand in a query and never
widen `connection()`. One mechanism, enforced by the database.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import get_settings

log = logging.getLogger(__name__)

_pool: ConnectionPool | None = None


def get_pool() -> ConnectionPool:
    """The process-wide connection pool, opened on first use.

    Opening lazily keeps `import app` working -- and the test suite running --
    on a machine with no database, which matters while the product still has
    endpoints that need no storage at all.
    """
    global _pool
    if _pool is None:
        settings = get_settings()
        _pool = ConnectionPool(
            settings.database_url,
            min_size=1,
            max_size=settings.db_pool_size,
            open=True,
            # A laptop that slept, or a pooler that restarted, leaves dead
            # connections behind; without this the next request (or the next
            # message to the bot) fails on one.
            check=ConnectionPool.check_connection,
            # dict rows: columns are read by name, so adding a column cannot
            # silently shift what a caller thinks it is reading.
            kwargs={"row_factory": dict_row},
        )
    return _pool


def close_pool() -> None:
    """Close the pool. For tests and for a clean shutdown."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def connection() -> Iterator[psycopg.Connection]:
    """An unscoped connection: migrations, health checks, admin work.

    Sees no rows in any table protected by row-level security.
    """
    with get_pool().connection() as conn:
        yield conn


@contextmanager
def tenant(company_id: UUID | str) -> Iterator[psycopg.Connection]:
    """A connection scoped to one company, for the length of one transaction.

    `set_config(..., is_local => true)` ties the setting to the transaction, so
    it is discarded when the connection returns to the pool. A leaked tenant
    id would be exactly the cross-company leak this is here to prevent.
    """
    with get_pool().connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT set_config('app.company_id', %s, true)", (str(company_id),))
        yield conn


@contextmanager
def platform() -> Iterator[psycopg.Connection]:
    """A connection for Infrava's own records (pilot_requests), not any company's.

    It opens one table and no tenant's: the tenant policies compare against
    app.company_id, which is not set here. Used only by app/pilots.py.
    """
    with get_pool().connection() as conn:
        conn.execute("SELECT set_config('app.platform', 'on', true)")
        yield conn


def database_ready() -> bool:
    """True if the database answers. Used by /health; never raises."""
    try:
        with connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            return True
    except Exception as exc:  # noqa: BLE001 - a health check reports, it does not fail
        log.warning("database not ready: %s", exc)
        return False
