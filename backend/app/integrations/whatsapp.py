"""WhatsApp Cloud API: read webhook payloads, download media, send replies.

Parsing is a pure function, so the webhook's shape is tested without Meta.
Sending and downloading go through httpx with the token from settings; a
missing token raises WhatsAppError rather than silently dropping a reply.

Docs: https://developers.facebook.com/docs/whatsapp/cloud-api
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx

from app.config import get_settings
from app.integrations.message import Inbound, split_text

log = logging.getLogger(__name__)

# WhatsApp's limit for one text message body.
MAX_TEXT = 4096


class WhatsAppError(RuntimeError):
    pass


def parse_webhook(payload: dict) -> list[Inbound]:
    """Every user message in a webhook payload. Status callbacks are ignored."""
    out: list[Inbound] = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            names = {
                c.get("wa_id"): (c.get("profile") or {}).get("name", "")
                for c in value.get("contacts", []) or []
            }
            for msg in value.get("messages", []) or []:
                mtype = msg.get("type")
                media_id = mime = None
                text = ""
                if mtype == "text":
                    kind, text = "text", (msg.get("text") or {}).get("body", "")
                elif mtype == "audio":
                    audio = msg.get("audio") or {}
                    kind, media_id, mime = "voice", audio.get("id"), audio.get("mime_type")
                elif mtype == "image":
                    image = msg.get("image") or {}
                    kind, media_id, mime = "photo", image.get("id"), image.get("mime_type")
                    text = image.get("caption", "")
                elif mtype == "document":
                    doc = msg.get("document") or {}
                    kind, media_id, mime = "file", doc.get("id"), doc.get("mime_type")
                    text = doc.get("caption", "")
                elif mtype == "interactive":
                    reply = msg.get("interactive") or {}
                    picked = reply.get("button_reply") or reply.get("list_reply") or {}
                    kind, text = "text", picked.get("title", "")
                elif mtype == "button":
                    kind, text = "text", (msg.get("button") or {}).get("text", "")
                else:
                    kind = "other"
                try:
                    sent_at = datetime.fromtimestamp(int(msg.get("timestamp", "0")), tz=UTC)
                except (TypeError, ValueError):
                    sent_at = datetime.now(UTC)
                sender = msg.get("from", "")
                out.append(
                    Inbound(
                        message_id=msg.get("id", ""),
                        sender=sender,
                        kind=kind,
                        text=text or "",
                        media_id=media_id,
                        mime_type=mime,
                        sent_at=sent_at,
                        sender_name=names.get(sender, ""),
                    )
                )
    return [m for m in out if m.message_id and m.sender]


def _base() -> tuple[str, dict[str, str]]:
    s = get_settings()
    if not s.whatsapp_enabled:
        raise WhatsAppError(
            "WhatsApp is not configured: set WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID."
        )
    return (
        f"{s.whatsapp_api_base}/{s.whatsapp_api_version}",
        {"Authorization": f"Bearer {s.whatsapp_token}"},
    )


def send_text(to: str, text: str, *, reply_to: str | None = None) -> list[str]:
    """Send a text reply. Returns the message ids WhatsApp assigned."""
    base, headers = _base()
    phone_id = get_settings().whatsapp_phone_number_id
    ids: list[str] = []
    for i, part in enumerate(split_text(text, MAX_TEXT)):
        body: dict = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": part},
        }
        if reply_to and i == 0:
            body["context"] = {"message_id": reply_to}
        resp = httpx.post(f"{base}/{phone_id}/messages", headers=headers, json=body, timeout=20)
        if resp.status_code >= 300:
            raise WhatsAppError(f"send failed ({resp.status_code}): {resp.text[:300]}")
        ids += [m.get("id", "") for m in resp.json().get("messages", [])]
    return ids


def mark_read(message_id: str) -> None:
    """Show the sender two blue ticks. Best effort: failure is only logged."""
    try:
        base, headers = _base()
        httpx.post(
            f"{base}/{get_settings().whatsapp_phone_number_id}/messages",
            headers=headers,
            json={"messaging_product": "whatsapp", "status": "read", "message_id": message_id},
            timeout=10,
        )
    except Exception as exc:  # noqa: BLE001 - a read receipt is never worth failing over
        log.info("could not mark %s read: %s", message_id, exc)


def download_media(media_id: str, max_bytes: int = 32 * 1024 * 1024) -> tuple[bytes, str]:
    """Fetch a voice note, photo or document. Returns (bytes, mime type).

    Two steps, as the Cloud API requires: the media id gives a short-lived
    URL, and that URL needs the same bearer token.
    """
    base, headers = _base()
    meta = httpx.get(f"{base}/{media_id}", headers=headers, timeout=20)
    if meta.status_code >= 300:
        raise WhatsAppError(f"media lookup failed ({meta.status_code}): {meta.text[:200]}")
    info = meta.json()
    if int(info.get("file_size") or 0) > max_bytes:
        raise WhatsAppError("media file is too large")
    data = httpx.get(info["url"], headers=headers, timeout=60, follow_redirects=True)
    if data.status_code >= 300:
        raise WhatsAppError(f"media download failed ({data.status_code})")
    if len(data.content) > max_bytes:
        raise WhatsAppError("media file is too large")
    return data.content, info.get("mime_type") or "application/octet-stream"
