"""Run the Telegram bot.

    python -m scripts.telegram_bot

Long polling: this process asks Telegram for messages, so it works from a
laptop with no public address or tunnel. Run exactly one copy per bot.
Messages sent while it is stopped are kept by Telegram for up to 24 hours and
are handled when it starts again, filed under the day they were sent.

It also sends the day's reminders (app/reminders.py), checked between polls,
so at most a minute late.

On a server it runs inside the API instead: set RUN_TELEGRAM_BOT=true.
"""

from __future__ import annotations

import logging
import sys

from app.agents.graph import close_checkpointer
from app.channels.telegram_poll import BotStopped, poll
from app.db.session import close_pool, database_ready
from app.integrations.telegram import TelegramClient, TelegramError

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if not database_ready():
        sys.exit("The database is not reachable. Start Postgres first.")
    try:
        poll(TelegramClient())
    except (BotStopped, TelegramError) as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        pass
    finally:
        close_checkpointer()
        close_pool()
