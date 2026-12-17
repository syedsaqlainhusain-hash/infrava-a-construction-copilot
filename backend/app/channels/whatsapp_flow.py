"""WhatsApp: who is writing, by phone number. The rest is conversation.py.

The webhook hands each message here. An unknown number gets one polite reply
and nothing else: no data is read for it.
"""

from __future__ import annotations

import logging

from app.auth import lookup_phone
from app.channels.conversation import Services, handle_message
from app.integrations.message import Inbound

log = logging.getLogger(__name__)

UNKNOWN_SENDER = (
    "This number is not registered with Infrava. Ask your company admin to add "
    "your mobile number to your profile."
)


def default_services() -> Services:
    from app.integrations import whatsapp
    from app.llm import transcribe

    return Services(
        send=whatsapp.send_text, download=whatsapp.download_media, transcribe=transcribe
    )


def handle_inbound(msg: Inbound, services: Services | None = None) -> str | None:
    """Process one message and send the reply. Returns the reply sent, if any."""
    services = services or default_services()
    who = lookup_phone(msg.sender)
    if who is None:
        log.info("message from unregistered number ending %s", msg.sender[-4:])
        services.send(msg.sender, UNKNOWN_SENDER)
        return UNKNOWN_SENDER
    return handle_message(msg, *who, services)
