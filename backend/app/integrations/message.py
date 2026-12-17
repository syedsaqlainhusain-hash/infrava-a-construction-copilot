"""One message from a person, whichever app it came from.

WhatsApp and Telegram payloads are parsed into this, and the conversation
(app/channels/conversation.py) only ever sees this.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Inbound:
    message_id: str  # unique across channels; what redeliveries are deduped by
    sender: str  # where a reply goes: a phone number, or a Telegram chat id
    kind: str  # text | voice | photo | file | other
    text: str  # body, or caption for media
    media_id: str | None
    mime_type: str | None
    sent_at: datetime
    sender_name: str = ""


def split_text(text: str, limit: int) -> list[str]:
    """Split a long reply on line breaks so no part exceeds the app's limit."""
    parts: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:limit])
            line = line[limit:]
        if len(current) + len(line) > limit:
            parts.append(current)
            current = ""
        current += line
    if current.strip():
        parts.append(current)
    return [p.rstrip("\n") for p in parts if p.strip()] or [""]
