"""Shared route dependencies.

`CurrentUser` is the only way a handler learns which company it is acting for.
No endpoint takes a company_id from the path, query or body: it comes from the
signed token or the request is rejected. That is what stops tenant isolation
from resting on a client being honest.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, Request, status

from app.auth import AuthError, Principal, read_token
from app.config import get_settings
from app.db.session import tenant


def current_principal(
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Read the bearer token and return who is calling.

    Two kinds of token arrive here. Clerk's are RS256 and checked against
    Clerk's published keys (app/clerk.py); Infrava's own are HS256 and
    checked against JWT_SECRET. The header only chooses which check runs:
    each verifier accepts its own algorithm and nothing else.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in first.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1].strip()
    try:
        algorithm = jwt.get_unverified_header(token).get("alg")
        if algorithm == "RS256":
            from app.clerk import NotInvited, read_clerk_token

            try:
                return read_clerk_token(token)
            except NotInvited as exc:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        if not get_settings().allow_password_login:
            raise AuthError("Sign in with your Infrava account.")
        return read_token(token)
    except (AuthError, jwt.PyJWTError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc) if isinstance(exc, AuthError) else "Invalid session.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


CurrentUser = Annotated[Principal, Depends(current_principal)]


def client_address(request: Request) -> str:
    """The visitor's address, for rate limits. See CLIENT_IP_HEADER in config."""
    header = get_settings().client_ip_header
    if header and (forwarded := request.headers.get(header, "").strip()):
        return forwarded
    return request.client.host if request.client else "-"


# A project is visible to a company admin and to the people on it. Everyone
# else in the company gets the same 404 as for a project that does not exist.
VISIBLE_PROJECTS = (
    "SELECT p.id, p.name, p.location, p.client FROM projects p"
    " WHERE (EXISTS (SELECT 1 FROM users u WHERE u.id = %(user)s AND u.is_admin)"
    "    OR EXISTS (SELECT 1 FROM project_members m"
    "               WHERE m.project_id = p.id AND m.user_id = %(user)s))"
)


def visible_projects(user: Principal) -> list[dict]:
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(VISIBLE_PROJECTS + " ORDER BY p.name", {"user": user.user_id})
        return cur.fetchall()


def project_or_404(user: Principal, project_id: UUID) -> dict:
    """Load a project this person may see, or raise 404.

    Row-level security already confines the lookup to their company; this
    confines it to their projects. The 404 is the same for "does not exist",
    "another company's" and "not yours", so it confirms nothing.
    """
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            VISIBLE_PROJECTS + " AND p.id = %(project)s",
            {"user": user.user_id, "project": project_id},
        )
        row = cur.fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    return row


def demo_limit(company_id: UUID) -> None:
    """Count a model-backed request; 429 once a demo company's day is used up."""
    from app.demo import DemoLimit, spend_model_call

    try:
        spend_model_call(company_id)
    except DemoLimit as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
