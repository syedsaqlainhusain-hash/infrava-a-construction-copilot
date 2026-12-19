"""Pilot requests, and giving an approved customer a company of their own.

A visitor fills in the form on the site. The request is saved and shown to
Infrava's owner, who approves or declines it. Approving makes an ordinary
company behind the same row-level security as any other: the person who asked
is its admin, and it holds one empty project under the name they gave. They
get in by signing in with that same email, which Clerk has to have verified,
so knowing somebody's email address is not enough to take their company.

Nobody is given a real company without that approval, because a real company
can send email and add people, and a demo company cannot (app/demo.py).
"""

from __future__ import annotations

import logging
from uuid import UUID, uuid4

import psycopg

from app.auth import Principal, register_user
from app.config import get_settings
from app.db.provision import create_company, create_project
from app.db.session import connection, platform, tenant
from app.demo import is_demo, release_demo_email

log = logging.getLogger(__name__)

# A public form needs a ceiling. Reached only by a flood, never by customers.
MAX_WAITING = 500


class PilotError(ValueError):
    """The request cannot be decided. The message says why."""


def is_platform_owner(user: Principal) -> bool:
    """Infrava's own people, named in PLATFORM_OWNERS, signed in with Clerk.

    Clerk only: it has checked that they hold the address. A password login
    proves less, since a company's admin chooses the passwords of the people
    they add, under any email they type.
    """
    return user.verified_email and user.email.lower() in get_settings().platform_owner_list


def save_request(
    *,
    company_name: str,
    contact_name: str,
    email: str,
    contact_role: str = "",
    phone: str = "",
    project_name: str = "",
    location: str = "",
) -> bool:
    """Keep a request. False if this email already has one waiting."""
    with platform() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM pilot_requests WHERE status = 'new'")
        if cur.fetchone()["n"] >= MAX_WAITING:
            raise PilotError("We have more requests than we can take right now. Try again later.")
        cur.execute(
            "INSERT INTO pilot_requests (id, company_name, contact_name, contact_role, email,"
            " phone, project_name, location) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT DO NOTHING",
            (
                uuid4(),
                company_name,
                contact_name,
                contact_role,
                email.lower(),
                phone,
                project_name,
                location,
            ),
        )
        return cur.rowcount == 1


def list_requests() -> list[dict]:
    """Every request, newest first, the ones still waiting before the rest."""
    with platform() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM pilot_requests ORDER BY status <> 'new', created_at DESC")
        return cur.fetchall()


def _held_by_real_company(email: str) -> bool:
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT company_id FROM auth_credentials WHERE lower(email) = lower(%s)", (email,)
        )
        row = cur.fetchone()
    return row is not None and not is_demo(row["company_id"])


def approve(
    request_id: UUID,
    *,
    decided_by: str,
    company_name: str | None = None,
    project_name: str | None = None,
    location: str | None = None,
) -> dict:
    """Make the company, its first project and its admin. Returns the request."""
    with platform() as conn, conn.cursor() as cur:
        # Claimed first, so two presses of Approve cannot make two companies.
        cur.execute(
            "UPDATE pilot_requests SET status = 'approved', decided_at = now(), decided_by = %s"
            " WHERE id = %s AND status <> 'approved' RETURNING *",
            (decided_by, request_id),
        )
        request = cur.fetchone()
    if request is None:
        raise PilotError("This request was already approved, or no longer exists.")

    try:
        if _held_by_real_company(request["email"]):
            raise PilotError(f"{request['email']} already belongs to a company on Infrava.")
        company = (company_name or request["company_name"]).strip()
        project = (project_name or request["project_name"]).strip() or "First project"
        where = (location if location is not None else request["location"]).strip()

        company_id = create_company(company)
        # They may have tried the demo with this email: the real company wins.
        release_demo_email(request["email"])
        admin = register_user(
            company_id, name=request["contact_name"], email=request["email"], is_admin=True
        )
        create_project(company_id, project, location=where or None)
        with tenant(company_id) as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO audit_log (company_id, actor, action, item_type, item_id)"
                " VALUES (%s, %s, 'pilot.approved', 'user', %s)",
                (company_id, f"platform:{decided_by}", admin.user_id),
            )
    except Exception as exc:
        with platform() as conn:
            conn.execute(
                "UPDATE pilot_requests SET status = 'new', decided_at = NULL, decided_by = NULL"
                " WHERE id = %s",
                (request_id,),
            )
        if isinstance(exc, psycopg.errors.UniqueViolation):
            raise PilotError(f"{request['email']} is already registered.") from exc
        raise

    with platform() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE pilot_requests SET company_id = %s, company_name = %s, project_name = %s,"
            " location = %s WHERE id = %s RETURNING *",
            (company_id, company, project, where, request_id),
        )
        log.info("pilot approved: company %s created", company_id)
        return cur.fetchone()


def decline(request_id: UUID, *, decided_by: str) -> dict:
    """Turn a request down. It is kept, and can still be approved later."""
    with platform() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE pilot_requests SET status = 'declined', decided_at = now(), decided_by = %s"
            " WHERE id = %s AND status = 'new' RETURNING *",
            (decided_by, request_id),
        )
        row = cur.fetchone()
    if row is None:
        raise PilotError("This request was already decided, or no longer exists.")
    return row
