"""The Telegram bot's loop: ask for messages, handle them, send reminders.

Run on its own by `scripts/telegram_bot.py`, or beside the API when
RUN_TELEGRAM_BOT is set. Hosted, they share one process on purpose: a photo the
bot saves has to be on the disk the API serves it from, and the search model
takes several hundred MB that need loading only once.
"""

from __future__ import annotations

import logging
import threading

from app.channels.telegram_flow import handle_update
from app.integrations.telegram import TelegramClient, TelegramError
from app.reminders import send_due

log = logging.getLogger("telegram_bot")

COMMANDS = [
    {"command": "project", "description": "See or change your project"},
    {"command": "approvals", "description": "Reports waiting for you"},
    {"command": "pdf", "description": "Latest daily report as a PDF"},
    {"command": "help", "description": "What Infrava can do"},
]
RESTART_SECONDS = 30


class BotStopped(RuntimeError):
    """The bot cannot go on. The message says what a person has to fix."""


def poll(client: TelegramClient, stop: threading.Event | None = None) -> None:
    """Handle messages until `stop` is set. Raises BotStopped if it cannot run."""
    stop = stop or threading.Event()
    me = client.call("getMe")
    if client.call("getWebhookInfo").get("url"):
        # Polling would need the webhook deleted, which could be production's.
        raise BotStopped("This bot has a webhook set; it cannot be polled at the same time.")
    client.call("setMyCommands", commands=COMMANDS)
    log.info("listening as @%s", me["username"])

    offset: int | None = None
    while not stop.is_set():
        try:
            updates = client.updates(offset)
        except TelegramError as exc:
            if exc.code == 409:
                raise BotStopped("Another copy of this bot is already running.") from exc
            if exc.code == 401:
                raise BotStopped(
                    "Telegram refused the token. Check TELEGRAM_BOT_TOKEN in .env."
                ) from exc
            log.warning("%s; retrying in 5 seconds", exc)
            stop.wait(5)
            continue
        for update in updates:
            try:
                handle_update(update, client)
            except Exception:
                log.exception("update %s could not be handled", update["update_id"])
            # Confirmed either way: one bad message must not block the rest.
            offset = update["update_id"] + 1
        try:
            send_due(client.send)
        except Exception:
            log.exception("reminders could not be checked")


def keep_polling(stop: threading.Event) -> None:
    """`poll`, started again whenever it stops: there is nobody at a server's keyboard.

    During a deploy the old copy may still be listening for a moment, and
    Telegram allows one.
    """
    while not stop.is_set():
        try:
            poll(TelegramClient(), stop)
        except (BotStopped, TelegramError) as exc:
            log.warning("%s Trying again in %d seconds.", exc, RESTART_SECONDS)
        except Exception:
            log.exception("the bot stopped; starting it again")
        stop.wait(RESTART_SECONDS)


def start_beside_api() -> threading.Event:
    """Run the bot in a background thread. Set the returned event to stop it."""
    # uvicorn shows only its own log lines; without this the bot would start,
    # fail and recover without a word in the host's logs.
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False
    stop = threading.Event()
    threading.Thread(target=keep_polling, args=(stop,), name="telegram-bot", daemon=True).start()
    return stop
