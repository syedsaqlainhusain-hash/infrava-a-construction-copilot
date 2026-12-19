"""Sign-in."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, EmailStr

from app.api.deps import CurrentUser, client_address
from app.auth import AuthError, authenticate, create_token
from app.config import get_settings

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    name: str
    email: str


class MeOut(BaseModel):
    user_id: str
    company_id: str
    name: str
    email: str
    is_admin: bool = False
    phone: str | None = None
    is_demo: bool = False
    company: str = ""
    # Runs Infrava itself: may decide on pilot requests.
    is_platform_owner: bool = False


# Failed attempts in the last WINDOW seconds, per email and per client
# address. In memory, so per process: enough to stop a script guessing from a
# laptop; production sign-in goes through Clerk, which has its own limits.
WINDOW = 15 * 60
MAX_PER_EMAIL = 5
MAX_PER_ADDRESS = 30
_failures: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def _recent(key: str, now: float) -> int:
    q = _failures[key]
    while q and q[0] < now - WINDOW:
        q.popleft()
    return len(q)


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, request: Request) -> LoginOut:
    if not get_settings().allow_password_login:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password sign-in is turned off. Sign in with your Infrava account.",
        )
    keys = (
        f"email:{str(body.email).lower()}",
        f"addr:{client_address(request)}",
    )
    now = time.monotonic()
    with _lock:
        if _recent(keys[0], now) >= MAX_PER_EMAIL or _recent(keys[1], now) >= MAX_PER_ADDRESS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed sign-ins. Wait 15 minutes and try again.",
                headers={"Retry-After": str(WINDOW)},
            )
    try:
        principal = authenticate(str(body.email), body.password)
    except AuthError as exc:
        with _lock:
            for key in keys:
                _failures[key].append(now)
        # 401 with the adapter's deliberately vague message: it does not say
        # whether the account exists.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    with _lock:
        _failures.pop(keys[0], None)
    return LoginOut(
        access_token=create_token(principal), name=principal.name, email=principal.email
    )


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser) -> MeOut:
    from app.db.session import tenant
    from app.pilots import is_platform_owner

    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT u.is_admin, u.phone, c.name AS company, c.is_demo FROM users u"
            " JOIN companies c ON c.id = u.company_id WHERE u.id = %s",
            (user.user_id,),
        )
        row = cur.fetchone() or {}
    return MeOut(
        user_id=str(user.user_id),
        company_id=str(user.company_id),
        name=user.name,
        email=user.email,
        is_admin=bool(row.get("is_admin")),
        phone=row.get("phone"),
        is_demo=bool(row.get("is_demo")),
        company=row.get("company") or "",
        is_platform_owner=is_platform_owner(user),
    )
