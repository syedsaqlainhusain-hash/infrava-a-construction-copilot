"""Tenant isolation, tested against the real database.

These are the tests that matter most in the whole suite. Rule 4 says one
contractor must never see another's rows, and the guarantee is only worth
something if the database refuses -- not if the application remembers to add a
WHERE clause. So each case here deliberately omits the filter and checks that
Postgres withholds the data anyway.

Skipped when no database is reachable, so the rest of the suite still runs on a
machine without one.
"""

from __future__ import annotations

import psycopg
import pytest

from app.db.provision import create_company, create_project
from app.db.session import connection, database_ready, tenant

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)


@pytest.fixture(scope="module")
def two_companies():
    """Two unrelated contractors, each with one project."""
    a = create_company("Shreeji Developers")
    b = create_company("Rival Infra")
    create_project(a, "Riverside Tower B", location="Pune")
    create_project(b, "Secret Metro Package 4", location="Mumbai")
    return a, b


def test_a_tenant_sees_only_its_own_projects(two_companies):
    a, _b = two_companies
    # Note the absence of any company_id filter: that is the point.
    with tenant(a) as conn, conn.cursor() as cur:
        cur.execute("SELECT name FROM projects")
        names = [r["name"] for r in cur.fetchall()]
    assert names == ["Riverside Tower B"]
    assert "Secret Metro Package 4" not in names


def test_the_other_tenant_sees_only_its_own(two_companies):
    _a, b = two_companies
    with tenant(b) as conn, conn.cursor() as cur:
        cur.execute("SELECT name FROM projects")
        names = [r["name"] for r in cur.fetchall()]
    assert names == ["Secret Metro Package 4"]


def test_an_unscoped_connection_sees_nothing(two_companies):
    """Failing closed: forgetting to scope returns no rows, not every row."""
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM projects")
        assert cur.fetchone()["n"] == 0
        cur.execute("SELECT count(*) AS n FROM companies")
        assert cur.fetchone()["n"] == 0


def test_a_tenant_cannot_write_into_another_company(two_companies):
    """WITH CHECK stops a row being planted under someone else's id."""
    a, b = two_companies
    with pytest.raises(psycopg.errors.Error), tenant(a) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO projects (company_id, name) VALUES (%s, %s)",
            (b, "Planted by the wrong tenant"),
        )


def test_a_tenant_cannot_read_another_companys_row_by_id(two_companies):
    """Even knowing the exact id does not help."""
    a, b = two_companies
    with tenant(a) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM companies WHERE id = %s", (b,))
        assert cur.fetchone()["n"] == 0
