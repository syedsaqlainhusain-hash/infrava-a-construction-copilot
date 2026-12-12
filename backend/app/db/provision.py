"""Creating tenants and the rows that hang off them.

Row-level security makes company creation slightly unusual: the policy on
`companies` only admits a row whose id equals the current tenant, so there is
no "outside" from which to insert one. Rather than granting the application a
role that can bypass the policies -- which would quietly undo rule 4 -- the id
is generated in Python first and used as the tenant for its own insert.

The effect is that even provisioning runs inside the isolation rules. There is
no code path in the application that can read across companies.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from app.db.session import tenant


def create_company(name: str) -> UUID:
    """Create a company and return its id."""
    company_id = uuid4()
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO companies (id, name) VALUES (%s, %s)",
            (company_id, name),
        )
    return company_id


def create_project(
    company_id: UUID, name: str, location: str | None = None, client: str | None = None
) -> UUID:
    """Create a project inside a company and return its id."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO projects (company_id, name, location, client)"
            " VALUES (%s, %s, %s, %s) RETURNING id",
            (company_id, name, location, client),
        )
        return cur.fetchone()["id"]
