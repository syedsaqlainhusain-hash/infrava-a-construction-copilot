"""What only matters once the API is on a server: the bot beside it, real addresses."""

from __future__ import annotations

import threading

import pytest
from starlette.requests import Request

from app.api.deps import client_address
from app.channels import telegram_poll
from app.channels.telegram_poll import BotStopped, keep_polling, poll
from app.config import get_settings
from app.integrations.telegram import TelegramError


def _request(**headers) -> Request:
    raw = [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw, "client": ("10.0.0.1", 1234)})


@pytest.fixture
def ip_header(monkeypatch):
    def use(name: str):
        monkeypatch.setenv("CLIENT_IP_HEADER", name)
        get_settings.cache_clear()

    yield use
    monkeypatch.undo()
    get_settings.cache_clear()


def test_a_forwarded_address_counts_only_when_the_host_is_known_to_send_it(ip_header):
    ip_header("")
    assert client_address(_request(x_real_ip="203.0.113.7")) == "10.0.0.1"
    ip_header("x-real-ip")
    assert client_address(_request(x_real_ip="203.0.113.7")) == "203.0.113.7"
    assert client_address(_request()) == "10.0.0.1"


class Bot:
    """A Telegram client that gives out the updates it was made with, then stops."""

    def __init__(self, stop, updates=(), webhook="", error=None):
        self.stop, self.batches, self.webhook, self.error = stop, [list(updates)], webhook, error
        self.offsets = []

    def call(self, method, **_):
        return {"getMe": {"username": "infrava"}, "getWebhookInfo": {"url": self.webhook}}.get(
            method
        )

    def updates(self, offset):
        self.offsets.append(offset)
        if self.error:
            raise self.error
        if self.batches:
            return self.batches.pop()
        self.stop.set()
        return []

    def send(self, *_, **__):
        raise AssertionError("nothing to send")


@pytest.fixture(autouse=True)
def no_reminders(monkeypatch):
    monkeypatch.setattr(telegram_poll, "send_due", lambda send: None)


def test_one_message_that_fails_does_not_hold_up_the_next(monkeypatch):
    stop, handled = threading.Event(), []

    def handle(update, client):
        handled.append(update["update_id"])
        if update["update_id"] == 1:
            raise RuntimeError("bad message")

    monkeypatch.setattr(telegram_poll, "handle_update", handle)
    bot = Bot(stop, [{"update_id": 1}, {"update_id": 2}])
    poll(bot, stop)
    assert handled == [1, 2]
    assert bot.offsets == [None, 3]


def test_a_second_copy_or_a_webhook_stops_the_bot():
    stop = threading.Event()
    with pytest.raises(BotStopped, match="already running"):
        poll(Bot(stop, error=TelegramError("conflict", 409)), stop)
    with pytest.raises(BotStopped, match="webhook"):
        poll(Bot(stop, webhook="https://example.com"), stop)


def test_beside_the_api_the_bot_is_started_again(monkeypatch):
    """The old copy may still be listening during a deploy."""
    stop, tries = threading.Event(), []

    def fake_poll(client, stop):
        tries.append(1)
        if len(tries) == 1:
            raise BotStopped("Another copy of this bot is already running.")
        stop.set()

    monkeypatch.setattr(telegram_poll, "poll", fake_poll)
    monkeypatch.setattr(telegram_poll, "TelegramClient", lambda: None)
    monkeypatch.setattr(telegram_poll, "RESTART_SECONDS", 0)
    keep_polling(stop)
    assert len(tries) == 2
