"""The model adapter when the provider is over its rate limit. No network."""

from __future__ import annotations

import httpx
import pytest

from app import llm
from app.config import get_settings


@pytest.fixture
def provider(monkeypatch):
    """Answers in order from `replies`; records how long the adapter waited."""
    state = {"replies": [], "waits": []}
    monkeypatch.setattr(get_settings(), "groq_api_key", "test-key")
    monkeypatch.setattr(llm.httpx, "post", lambda url, **kw: state["replies"].pop(0))
    monkeypatch.setattr(llm.time, "sleep", state["waits"].append)
    return state


def _limited(retry_after: str) -> httpx.Response:
    return httpx.Response(
        429, headers={"retry-after": retry_after}, text="Rate limit in organization org_secret"
    )


OK = httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})


def test_a_short_rate_limit_is_waited_out(provider):
    provider["replies"] = [_limited("4"), _limited("2"), OK]
    assert llm.chat("writer", [{"role": "user", "content": "hi"}]) == "hello"
    assert provider["waits"] == [4.0, 2.0]


def test_a_long_rate_limit_gives_a_plain_message(provider):
    provider["replies"] = [_limited("6"), _limited("6")]
    with pytest.raises(llm.LLMError) as exc:
        llm.chat("writer", [{"role": "user", "content": "hi"}])
    assert str(exc.value) == llm.BUSY
    assert "org_secret" not in str(exc.value)
    assert provider["waits"] == [6.0]


def test_an_unreadable_wait_still_ends(provider):
    provider["replies"] = [_limited("soon")] * 4
    with pytest.raises(llm.LLMError):
        llm.chat("writer", [{"role": "user", "content": "hi"}])
    assert provider["waits"] == [3.0, 3.0, 3.0]
