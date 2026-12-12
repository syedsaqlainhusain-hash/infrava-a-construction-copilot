"""HTTP routes: health, chat (web app), WhatsApp webhook."""

from __future__ import annotations

import hashlib
import hmac
import uuid
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from app.api.deps import CurrentUser, project_or_404
from app.config import get_settings
from app.tools.materials import EXAMPLE_NORMS, MaterialStock, ReconciliationRow, WorkDone, reconcile

router = APIRouter()
_graph = None


def get_graph():
    global _graph
    if _graph is None:
        from app.agents.graph import build_graph

        _graph = build_graph()
    return _graph


@router.get("/health")
def health() -> dict:
    s = get_settings()
    return {"status": "ok", "app": s.app_name, "tagline": s.tagline}


class ChatIn(BaseModel):
    message: str
    sender_role: str = "site_engineer"
    # Optional: a greeting or a general question needs no project. A document
    # question does, and the agent says so rather than answering without one.
    project_id: UUID | None = None


class ChatOut(BaseModel):
    thread_id: str
    intent: str
    reply: str
    citations: list[dict] = []


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn, user: CurrentUser) -> ChatOut:
    """One doorway for the whole company: classify, then route to an agent."""
    project_name = None
    if body.project_id is not None:
        project_name = project_or_404(user.company_id, body.project_id)["name"]

    thread_id = str(uuid.uuid4())
    result = get_graph().invoke(
        {
            "message": body.message,
            "sender_role": body.sender_role,
            # From the signed token, never from the request body: a caller
            # cannot ask questions of another company's documents by naming
            # a different company.
            "company_id": str(user.company_id),
            "project_id": str(body.project_id) if body.project_id else None,
            "project_name": project_name,
        },
        config={"configurable": {"thread_id": thread_id}},
    )
    return ChatOut(
        thread_id=thread_id,
        intent=result["route"]["intent"],
        reply=result.get("reply", ""),
        citations=result.get("citations", []),
    )


class ReconcileIn(BaseModel):
    work: list[WorkDone]
    stock: list[MaterialStock]
    tolerance_pct: float = 3.0


@router.post("/materials/reconcile", response_model=list[ReconciliationRow])
def materials_reconcile(body: ReconcileIn, user: CurrentUser) -> list[ReconciliationRow]:
    """Reconcile work done against material issued, using EXAMPLE_NORMS.

    Still a demo in one respect: the norms are placeholders rather than this
    project's own mix designs from `consumption_norms`. The arithmetic itself
    is the tested production code, and it runs in Python -- the model is not
    involved in it (rule 1).
    """
    try:
        return reconcile(body.work, body.stock, EXAMPLE_NORMS, body.tolerance_pct)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------- WhatsApp Cloud API ----------


@router.get("/webhooks/whatsapp", response_class=PlainTextResponse)
def whatsapp_verify(
    mode: str = Query(alias="hub.mode"),
    token: str = Query(alias="hub.verify_token"),
    challenge: str = Query(alias="hub.challenge"),
) -> str:
    if mode == "subscribe" and token == get_settings().whatsapp_verify_token:
        return challenge
    raise HTTPException(status_code=403, detail="Verification failed")


def _valid_signature(body: bytes, signature: str | None) -> bool:
    secret = get_settings().whatsapp_app_secret
    if not secret or not signature or not signature.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.removeprefix("sha256="))


def _handle_whatsapp_text(sender: str, text: str) -> None:
    # TODO: look up sender -> company/project/role, dedupe by message id, reply via Cloud API.
    get_graph().invoke(
        {"message": text, "sender_role": "site_engineer", "project_id": "demo"},
        config={"configurable": {"thread_id": f"wa-{sender}-{uuid.uuid4()}"}},
    )


@router.post("/webhooks/whatsapp")
async def whatsapp_incoming(
    request: Request,
    background: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None),
) -> dict:
    raw = await request.body()
    if not _valid_signature(raw, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="Bad signature")
    payload = await request.json()
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                if msg.get("type") == "text":
                    background.add_task(_handle_whatsapp_text, msg["from"], msg["text"]["body"])
    # Acknowledge fast; work continues in the background.
    return {"status": "received"}
