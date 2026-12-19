"""Telegram Bot API: read updates, download media, send replies.

Telegram puts the bot token in the URL of every request. httpx logs URLs, and
its exceptions carry them, so both are redacted here: the token must never
reach a log file.

Docs: https://core.telegram.org/bots/api
"""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime
from pathlib import PurePosixPath

import httpx

from app.config import get_settings
from app.integrations.message import Inbound, split_text

log = logging.getLogger(__name__)

MAX_TEXT = 4096
# The Bot API will not serve a larger file to a bot.
MAX_FILE_BYTES = 20 * 1024 * 1024

_TOKEN_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]+")

_MIME_BY_SUFFIX = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}

# (button label, callback data). Telegram allows 64 bytes of callback data.
Option = tuple[str, str]


def redact(text: object) -> str:
    return _TOKEN_RE.sub("bot<token>", str(text))


class _RedactToken(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = redact(record.getMessage()), ()
        return True


logging.getLogger("httpx").addFilter(_RedactToken())


class TelegramError(RuntimeError):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(redact(message))
        self.code = code


def parse_message(message: dict) -> Inbound:
    """A Telegram `message` object as an Inbound. Pure; no network."""
    chat_id = message["chat"]["id"]
    media_id = mime = None
    text = message.get("text") or message.get("caption") or ""
    if "text" in message:
        kind = "text"
    elif voice := message.get("voice") or message.get("audio"):
        kind, media_id = "voice", voice["file_id"]
        mime = voice.get("mime_type") or "audio/ogg"
    elif photos := message.get("photo"):
        # The same photo in several sizes, smallest first.
        kind, media_id, mime = "photo", photos[-1]["file_id"], "image/jpeg"
    elif doc := message.get("document"):
        kind, media_id, mime = "file", doc["file_id"], doc.get("mime_type")
    else:
        kind = "other"
    person = message.get("from") or {}
    return Inbound(
        message_id=f"tg:{chat_id}:{message['message_id']}",
        sender=str(chat_id),
        kind=kind,
        text=text,
        media_id=media_id,
        mime_type=mime,
        sent_at=datetime.fromtimestamp(message["date"], tz=UTC),
        sender_name=" ".join(p for p in (person.get("first_name"), person.get("last_name")) if p),
    )


class TelegramClient:
    def __init__(self, token: str | None = None, http: httpx.Client | None = None):
        s = get_settings()
        self._token = token or s.telegram_bot_token
        if not self._token:
            raise TelegramError("Telegram is not configured: set TELEGRAM_BOT_TOKEN in .env.")
        self._base = s.telegram_api_base.rstrip("/")
        self._http = http or httpx.Client()

    def call(self, method: str, *, timeout: float = 20, **params) -> object:
        """Call a Bot API method. Waits once if Telegram says to slow down."""
        url = f"{self._base}/bot{self._token}/{method}"
        for attempt in (1, 2):
            try:
                resp = self._http.post(url, json=params, timeout=timeout)
                body = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                # `from None`: the original exception carries the URL.
                raise TelegramError(f"{method} failed: {exc}") from None
            if body.get("ok"):
                return body["result"]
            wait = (body.get("parameters") or {}).get("retry_after")
            if wait and wait <= 30 and attempt == 1:
                time.sleep(wait)
                continue
            raise TelegramError(
                f"{method} refused: {body.get('description')}", body.get("error_code")
            )
        raise AssertionError("unreachable")

    def send(
        self,
        chat_id: str,
        text: str,
        *,
        reply_to: str | None = None,
        options: list[list[Option]] | None = None,
        reply_markup: dict | None = None,
    ) -> None:
        """Send plain text. Buttons, if any, go under the last part.

        No parse_mode: an activity named "slab_7*" must arrive as typed, not
        be refused as broken formatting.
        """
        if options:
            reply_markup = {
                "inline_keyboard": [
                    [{"text": label, "callback_data": data} for label, data in row]
                    for row in options
                ]
            }
        parts = split_text(text, MAX_TEXT)
        for i, part in enumerate(parts):
            params: dict = {"chat_id": chat_id, "text": part}
            if reply_to and i == 0:
                params["reply_parameters"] = {
                    "message_id": int(reply_to.rsplit(":", 1)[-1]),
                    "allow_sending_without_reply": True,
                }
            if reply_markup and i == len(parts) - 1:
                params["reply_markup"] = reply_markup
            self.call("sendMessage", **params)

    def send_document(self, chat_id: str, filename: str, data: bytes, caption: str = "") -> None:
        url = f"{self._base}/bot{self._token}/sendDocument"
        try:
            body = self._http.post(
                url,
                data={"chat_id": chat_id, "caption": caption},
                files={"document": (filename, data, "application/pdf")},
                timeout=60,
            ).json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TelegramError(f"sendDocument failed: {exc}") from None
        if not body.get("ok"):
            raise TelegramError(
                f"sendDocument refused: {body.get('description')}", body.get("error_code")
            )

    def typing(self, chat_id: str) -> None:
        """Show "typing...". Best effort."""
        try:
            self.call("sendChatAction", chat_id=chat_id, action="typing")
        except TelegramError as exc:
            log.info("typing indicator not sent: %s", exc)

    def answer_callback(self, callback_id: str) -> None:
        """Stop the spinner on a pressed button. Best effort."""
        try:
            self.call("answerCallbackQuery", callback_query_id=callback_id)
        except TelegramError as exc:
            log.info("button press not acknowledged: %s", exc)

    def clear_buttons(self, chat_id: str, message_id: int) -> None:
        """Remove the buttons from a decided item. Best effort."""
        try:
            self.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id)
        except TelegramError as exc:
            log.info("buttons not removed: %s", exc)

    def download(self, file_id: str) -> tuple[bytes, str]:
        info = self.call("getFile", file_id=file_id)
        path = info["file_path"]
        url = f"{self._base}/file/bot{self._token}/{path}"
        try:
            resp = self._http.get(url, timeout=60)
        except httpx.HTTPError as exc:
            raise TelegramError(f"file download failed: {exc}") from None
        if resp.status_code != 200:
            raise TelegramError(f"file download failed ({resp.status_code})")
        if len(resp.content) > MAX_FILE_BYTES:
            raise TelegramError("file is too large")
        suffix = PurePosixPath(path).suffix.lower()
        return resp.content, _MIME_BY_SUFFIX.get(suffix, "application/octet-stream")

    def updates(self, offset: int | None, wait: int = 50) -> list[dict]:
        """Long-poll for updates. Asking for offset N confirms everything before N."""
        # `timeout` here is Telegram's own parameter (how long it holds the
        # request), so it goes in the body; the HTTP timeout must outlast it.
        params: dict = {
            "timeout": wait,
            "allowed_updates": ["message", "edited_message", "callback_query"],
        }
        if offset is not None:
            params["offset"] = offset
        url = f"{self._base}/bot{self._token}/getUpdates"
        try:
            body = self._http.post(url, json=params, timeout=wait + 15).json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TelegramError(f"getUpdates failed: {exc}") from None
        if not body.get("ok"):
            raise TelegramError(
                f"getUpdates refused: {body.get('description')}", body.get("error_code")
            )
        return body["result"]
