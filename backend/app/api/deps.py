"""Shared route dependencies.

`CurrentUser` is the only way a handler learns which company it is acting for.
No endpoint takes a company_id from the path, query or body: it comes from the
signed token or the request is rejected. That is what stops tenant isolation
from resting on a client being honest.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status

from app.auth import AuthError, Principal, read_token
from app.db.session import tenant


def current_principal(
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Read the bearer token and return who is calling."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in first.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return read_token(authorization.split(" ", 1)[1].strip())
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


CurrentUser = Annotated[Principal, Depends(current_principal)]


def project_or_404(company_id: UUID, project_id: UUID) -> dict:
    """Load a project belonging to this company, or raise 404.

    The row-level security policies would hide another company's project
    anyway, so this is about the response rather than the protection: 404
    reads clearly and, by being the same answer for "does not exist" and
    "belongs to someone else", does not confirm that an id exists elsewhere.
    """
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, location, client FROM projects WHERE id = %s", (project_id,))
        row = cur.fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    return row
