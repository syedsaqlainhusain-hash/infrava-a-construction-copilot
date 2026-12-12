"""Shared route dependencies.

`CurrentUser` is the only way a handler learns which company it is acting for.
No endpoint takes a company_id from the path, query or body: it comes from the
signed token or the request is rejected. That is what stops tenant isolation
from resting on a client being honest.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from app.auth import AuthError, Principal, read_token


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
