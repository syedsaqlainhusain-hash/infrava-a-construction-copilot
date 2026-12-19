"""Run the Telegram bot.

    python -m scripts.telegram_bot

Long polling: this process asks Telegram for messages, so it works from a
laptop with no public address or tunnel. Run exactly one copy per bot.
Messages sent while it is stopped are kept by Telegram for up to 24 hours and
are handled when it starts again, filed under the day they were sent.

It also sends the day's reminders (app/reminders.py), checked between polls,
so at most a minute late.
"""

from __future__ import annotations

import logging
import sys
import time

from app.agents.graph import close_checkpointer
from app.channels.telegram_flow import handle_update
from app.db.session import close_pool, database_ready
from app.integrations.telegram import TelegramClient, TelegramError
from app.reminders import send_due

log = logging.getLogger("telegram_bot")

COMMANDS = [
    {"command": "project", "description": "See or change your project"},
    {"command": "approvals", "description": "Reports waiting for you"},
    {"command": "pdf", "description": "Latest daily report as a PDF"},
    {"command": "help", "description": "What Infrava can do"},
]


def run(client: TelegramClient) -> None:
    me = client.call("getMe")
    if client.call("getWebhookInfo").get("url"):
        # Polling would need the webhook deleted, which could be production's.
        sys.exit("This bot has a webhook set; it cannot be polled at the same time.")
    client.call("setMyCommands", commands=COMMANDS)
    log.info("listening as @%s", me["username"])

    offset: int | None = None
    while True:
        try:
            updates = client.updates(offset)
        except TelegramError as exc:
            if exc.code == 409:
                sys.exit("Another copy of this bot is already running.")
            if exc.code == 401:
                sys.exit("Telegram refused the token. Check TELEGRAM_BOT_TOKEN in .env.")
            log.warning("%s; retrying in 5 seconds", exc)
            time.sleep(5)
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


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if not database_ready():
        sys.exit("The database is not reachable. Start Postgres first.")
    try:
        run(TelegramClient())
    except TelegramError as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        pass
    finally:
        close_checkpointer()
        close_pool()
