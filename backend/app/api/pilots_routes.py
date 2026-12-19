"""The public pilot form, and the owner's page for deciding on requests."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app import pilots
from app.api.deps import CurrentUser, client_address
from app.auth import Principal
from app.pilot_sheet import sync_soon, workbook_bytes

router = APIRouter(prefix="/pilots", tags=["pilots"])


class PilotIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    company_name: str = Field(min_length=2, max_length=200)
    contact_name: str = Field(min_length=2, max_length=200)
    contact_role: str = Field(default="", max_length=100)
    email: EmailStr = Field(max_length=254)
    phone: str = Field(default="", max_length=30)
    project_name: str = Field(default="", max_length=200)
    location: str = Field(default="", max_length=200)
    # Hidden on the page. A person leaves it empty; a form-filling bot does not.
    website: str = Field(default="", max_length=200)


class PilotSaved(BaseModel):
    message: str


class PilotOut(BaseModel):
    id: str
    company_name: str
    contact_name: str
    contact_role: str
    email: str
    phone: str
    project_name: str
    location: str
    status: Literal["new", "approved", "declined"]
    created_at: datetime
    decided_at: datetime | None


class ApproveIn(BaseModel):
    """What the owner corrected before approving; what is absent stays as asked."""

    model_config = ConfigDict(str_strip_whitespace=True)

    company_name: str | None = Field(default=None, min_length=2, max_length=200)
    project_name: str | None = Field(default=None, min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=200)


def _out(r: dict) -> PilotOut:
    return PilotOut(**{**{k: r[k] for k in PilotOut.model_fields}, "id": str(r["id"])})


# Requests per client address, in memory, like the sign-in limit.
WINDOW = 60 * 60
MAX_PER_ADDRESS = 5
_sent: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def _limit(address: str) -> None:
    now = time.monotonic()
    with _lock:
        q = _sent[address]
        while q and q[0] < now - WINDOW:
            q.popleft()
        if len(q) >= MAX_PER_ADDRESS:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Too many requests from here. Try again in an hour.",
                headers={"Retry-After": str(WINDOW)},
            )
        q.append(now)


@router.post("", response_model=PilotSaved, status_code=status.HTTP_201_CREATED)
def request_pilot(body: PilotIn, request: Request) -> PilotSaved:
    """Public: no sign-in. Answers the same whether or not the email is known."""
    _limit(client_address(request))
    if not body.website:
        try:
            pilots.save_request(**body.model_dump(exclude={"website"}))
        except pilots.PilotError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
        sync_soon()
    return PilotSaved(message="Request received.")


def owner(user: CurrentUser) -> Principal:
    if not pilots.is_platform_owner(user):
        # As for a page that does not exist: a customer need not know it does.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return user


Owner = Annotated[Principal, Depends(owner)]


@router.get("", response_model=list[PilotOut])
def list_pilots(user: Owner) -> list[PilotOut]:
    sync_soon()  # catches up if the API was restarted while the file was open
    return [_out(r) for r in pilots.list_requests()]


@router.get("/export.xlsx")
def export(user: Owner) -> Response:
    return Response(
        workbook_bytes(pilots.list_requests()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="pilot-requests.xlsx"'},
    )


@router.post("/{request_id}/approve", response_model=PilotOut)
def approve(request_id: UUID, body: ApproveIn, user: Owner) -> PilotOut:
    try:
        row = pilots.approve(request_id, decided_by=user.email, **body.model_dump())
    except pilots.PilotError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    sync_soon()
    return _out(row)


@router.post("/{request_id}/decline", response_model=PilotOut)
def decline(request_id: UUID, user: Owner) -> PilotOut:
    try:
        row = pilots.decline(request_id, decided_by=user.email)
    except pilots.PilotError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    sync_soon()
    return _out(row)
