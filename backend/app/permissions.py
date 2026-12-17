"""Who may do what. The blueprint's role table, in code.

Tenant isolation (which company) is the database's job. This module answers
the next question: within the company, is *this person* allowed to do this on
*this project*? A company admin may do everything; everyone else acts through
their role on a project (`project_members`).

| Action                         | Roles                                   |
| ------------------------------ | --------------------------------------- |
| approve a daily report         | site_engineer, project_manager          |
| approve anything else          | project_manager                         |
| norms, plan, BOQ               | qs, project_manager                     |
| store entries, stock counts    | store_keeper, site_engineer, project_manager |
| members, report recipients     | project_manager                         |
| correct updates, submit report | site_engineer, project_manager          |
| upload documents (BOQ: planners)| site_engineer, qs, project_manager      |
| see a project at all           | its members                             |
| users, projects, integrations  | company admin only                      |
"""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status

from app.db.session import tenant

ROLES = ("site_engineer", "project_manager", "qs", "store_keeper", "admin")

APPROVERS = {
    "daily_report": {"site_engineer", "project_manager", "admin"},
}
DEFAULT_APPROVERS = {"project_manager", "admin"}

PLANNERS = {"qs", "project_manager", "admin"}
STORE = {"store_keeper", "site_engineer", "project_manager", "admin"}
MANAGERS = {"project_manager", "admin"}
# Send site updates for the record, correct them, submit the day's report.
REPORTERS = {"site_engineer", "project_manager", "admin"}
UPLOADERS = {"site_engineer", "qs", "project_manager", "admin"}


def is_admin(company_id: UUID, user_id: UUID) -> bool:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT is_admin FROM users WHERE id = %s", (user_id,))
        row = cur.fetchone()
    return bool(row and row["is_admin"])


def project_role(company_id: UUID, project_id: UUID, user_id: UUID) -> str | None:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT role FROM project_members WHERE project_id = %s AND user_id = %s",
            (project_id, user_id),
        )
        row = cur.fetchone()
    return row["role"] if row else None


def can(company_id: UUID, user_id: UUID, project_id: UUID | None, roles: set[str]) -> bool:
    if is_admin(company_id, user_id):
        return True
    if project_id is None:
        return False
    return project_role(company_id, project_id, user_id) in roles


def require(
    company_id: UUID, user_id: UUID, project_id: UUID | None, roles: set[str], what: str
) -> None:
    """Raise 403 unless the user holds one of `roles` on the project (or is admin)."""
    if not can(company_id, user_id, project_id, roles):
        needed = ", ".join(sorted(r.replace("_", " ") for r in roles if r != "admin"))
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Only a company admin or a {needed} on this project can {what}.",
        )


def require_admin(company_id: UUID, user_id: UUID, what: str) -> None:
    if not is_admin(company_id, user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Only a company admin can {what}.",
        )


def approvers_for(item_type: str) -> set[str]:
    return APPROVERS.get(item_type, DEFAULT_APPROVERS)
