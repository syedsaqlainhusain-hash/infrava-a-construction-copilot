"""Telegram: linking a person to their profile, buttons, and the conversation.

Text, voice and photos go through app/channels/conversation.py, the same flow
WhatsApp uses. What is specific to Telegram is here:

* **Linking.** Telegram does not reveal a phone number. The person taps
  "Share my number" once; the contact must be their own (Telegram stamps it
  with the account it belongs to, and it has to match the sender), and the
  number must already be on an Infrava profile.
* **Buttons.** Projects and approvals are chosen by tapping. A button carries
  only an id; whether this person may use it is checked again on every press,
  because an old message keeps its buttons after a role changes.
* **Private chats only.** A bot added to a group stays silent there: replies
  hold company data, and a group can hold anyone.
"""

from __future__ import annotations

import logging
import re
from uuid import UUID

from app.auth import link_telegram, lookup_telegram
from app.channels.conversation import (
    HELP,
    Services,
    decide_by_id,
    handle_message,
    select_project,
)
from app.integrations.telegram import TelegramClient, parse_message

log = logging.getLogger(__name__)

ASK_NUMBER = (
    "Welcome to Infrava. To connect you to your company, tap 'Share my number' below.\n"
    "It must be the mobile number on your Infrava profile."
)
# A typed number proves nothing (it could be anyone's); a shared contact is
# stamped by Telegram as the sender's own. Say so rather than repeat ASK_NUMBER.
TYPED_NUMBER = (
    "Please don't type the number. Tap the 'Share my number' button below "
    "(if you can't see it, tap the keyboard icon next to the message box)."
)
NOT_YOURS = "Please share your own number, using the 'Share my number' button."
NOT_REGISTERED = (
    "That number is not on any Infrava profile. Ask your company admin to add it, "
    "then tap 'Share my number' again."
)
EDITED = (
    "I can't pick up edited messages. Your original message still stands; "
    "tell your engineer if a figure in it was wrong."
)
_SHARE_KEYBOARD = {
    "keyboard": [[{"text": "Share my number", "request_contact": True}]],
    "resize_keyboard": True,
    "one_time_keyboard": True,
}
# Carried in the bot's own question, so the reply to it needs no stored state.
_REASON_RE = re.compile(r"\(ref ([0-9a-f-]{36})\)\s*$")


def telegram_services(client: TelegramClient) -> Services:
    from app.llm import transcribe

    return Services(
        send=client.send,
        download=client.download,
        transcribe=transcribe,
        channel="telegram",
        buttons=True,
        send_document=client.send_document,
    )


def _plain_command(text: str) -> str:
    """'/project@Infravabot 2' -> 'project 2'. Other text is returned unchanged."""
    m = re.match(r"^/([a-z_]+)(?:@\w+)?\s*(.*)$", text.strip(), re.IGNORECASE | re.DOTALL)
    if not m:
        return text
    if m.group(1).lower() in {"start", "help"}:
        return "help"
    return f"{m.group(1)} {m.group(2)}".strip()


def handle_update(update: dict, client: TelegramClient, services: Services | None = None) -> None:
    """Process one update from Telegram."""
    if "callback_query" in update:
        _handle_button(update["callback_query"], client)
        return

    edited = update.get("edited_message")
    message = update.get("message") or edited
    if not message or message["chat"].get("type") != "private":
        return
    chat_id = str(message["chat"]["id"])
    telegram_id = message["from"]["id"]

    contact = message.get("contact")
    if contact and not edited:
        _link(chat_id, telegram_id, contact, client)
        return

    who = lookup_telegram(telegram_id)
    if who is None:
        typed = re.sub(r"[\s+\-()]", "", message.get("text") or "")
        reply = TYPED_NUMBER if typed.isdigit() and len(typed) >= 8 else ASK_NUMBER
        client.send(chat_id, reply, reply_markup=_SHARE_KEYBOARD)
        return
    if edited:
        client.send(chat_id, EDITED)
        return
    company_id, user_id = who

    # An answer to "What needs fixing?", asked by the Send back button.
    asked = message.get("reply_to_message") or {}
    ref = _REASON_RE.search(asked.get("text") or "")
    if ref and (asked.get("from") or {}).get("is_bot"):
        reason = (message.get("text") or "").strip()
        if not reason:
            client.send(chat_id, "Please type the reason. Press 'Send back' to try again.")
            return
        approval_id = UUID(ref.group(1))
        client.send(
            chat_id,
            decide_by_id(company_id, user_id, approval_id, approved=False, comment=reason),
        )
        return

    if "text" in message:
        message = {**message, "text": _plain_command(message["text"])}
    client.typing(chat_id)
    handle_message(
        parse_message(message), company_id, user_id, services or telegram_services(client)
    )


def _link(chat_id: str, telegram_id: int, contact: dict, client: TelegramClient) -> None:
    if contact.get("user_id") != telegram_id:
        client.send(chat_id, NOT_YOURS, reply_markup=_SHARE_KEYBOARD)
        return
    name = link_telegram(telegram_id, contact.get("phone_number") or "")
    if name is None:
        client.send(chat_id, NOT_REGISTERED, reply_markup=_SHARE_KEYBOARD)
        return
    client.send(
        chat_id,
        f"Connected. Hello {name}.\n\n{HELP}",
        reply_markup={"remove_keyboard": True},
    )


def _handle_button(query: dict, client: TelegramClient) -> None:
    client.answer_callback(query["id"])
    message = query.get("message") or {}
    chat = message.get("chat") or {}
    if chat.get("type") != "private":
        return
    chat_id = str(chat["id"])
    who = lookup_telegram(query["from"]["id"])
    if who is None:
        client.send(chat_id, ASK_NUMBER, reply_markup=_SHARE_KEYBOARD)
        return
    company_id, user_id = who

    action, _, raw = (query.get("data") or "").partition(":")
    try:
        item_id = UUID(raw)
    except ValueError:
        log.warning("button with unreadable data ignored")
        return

    if action == "project":
        client.send(chat_id, select_project(company_id, user_id, item_id))
    elif action == "approve":
        answer = decide_by_id(company_id, user_id, item_id, approved=True)
        client.clear_buttons(chat_id, message["message_id"])
        client.send(chat_id, answer)
    elif action == "reject":
        client.send(
            chat_id,
            f"What needs fixing? Reply to this message with the reason.\n(ref {item_id})",
            reply_markup={"force_reply": True},
        )
