"""Model adapter. The ONLY place that talks to a model provider.

Agents ask for a *role* (router, extractor, writer, reviewer); this module maps the
role to a model id from settings. Any OpenAI-compatible endpoint works: Groq today,
a self-hosted Qwen behind vLLM tomorrow (just change LLM_BASE_URL and model ids).
"""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime
from typing import Literal

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

Role = Literal["router", "extractor", "writer", "reviewer"]


# The provider's per-minute limit (429) usually clears in a few seconds. Wait it
# out, but not past what the web app allows a request (20 seconds).
MAX_RATE_LIMIT_WAIT = 10.0
BUSY = "The AI service is busy (its per-minute limit was reached). Please try again in a minute."


class LLMError(RuntimeError):
    pass


def _post(url: str, **kwargs) -> httpx.Response:
    """POST, waiting and retrying while the provider says it is over its rate limit."""
    waited = 0.0
    while True:
        resp = httpx.post(url, **kwargs)
        if resp.status_code != 429:
            return resp
        try:
            wait = max(float(resp.headers.get("retry-after", "")), 0.5)
        except ValueError:
            wait = 3.0
        if waited + wait > MAX_RATE_LIMIT_WAIT:
            # Logged, not shown: the provider's text names our account.
            log.warning("model rate limit: %s", resp.text[:300])
            raise LLMError(BUSY)
        time.sleep(wait)
        waited += wait


def _model_for(role: Role) -> str:
    s = get_settings()
    return {
        "router": s.model_router,
        "extractor": s.model_extractor,
        "writer": s.model_writer,
        "reviewer": s.model_reviewer,
    }[role]


def chat(
    role: Role,
    messages: list[dict[str, str]],
    *,
    json_mode: bool = False,
    temperature: float = 0.0,
    timeout: float = 60.0,
) -> str:
    """Send a chat completion and return the text of the first choice."""
    s = get_settings()
    if not s.groq_api_key:
        raise LLMError("GROQ_API_KEY is not set. Copy .env.example to .env and add it.")
    payload: dict = {
        "model": _model_for(role),
        "messages": messages,
        "temperature": temperature,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    started = datetime.now(UTC)
    try:
        resp = _post(
            f"{s.llm_base_url}/chat/completions",
            headers={"Authorization": f"Bearer {s.groq_api_key}"},
            json=payload,
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        _trace(role, payload["model"], messages, None, started, error=str(exc))
        raise LLMError(f"Model unreachable: {exc}") from exc
    if resp.status_code != 200:
        _trace(role, payload["model"], messages, None, started, error=resp.text[:300])
        raise LLMError(f"Model call failed ({resp.status_code}): {resp.text[:300]}")
    body = resp.json()
    text = body["choices"][0]["message"]["content"]
    _trace(role, payload["model"], messages, text, started, usage=body.get("usage"))
    return text


def _trace(role, model, messages, output, started, *, usage=None, error=None) -> None:
    """Report the call to Langfuse when configured. Never raises."""
    try:
        from app.integrations.tracing import trace_generation

        trace_generation(
            role=role,
            model=model,
            messages=messages,
            output=output,
            started=started,
            ended=datetime.now(UTC),
            usage=usage,
            error=error,
        )
    except Exception as exc:  # noqa: BLE001 - tracing is never worth failing a request
        log.debug("trace not sent: %s", exc)


def chat_json(role: Role, messages: list[dict[str, str]], **kwargs) -> dict:
    """Chat in JSON mode and parse the result. Retries once on invalid JSON."""
    last_error: Exception | None = None
    for _ in range(2):
        text = chat(role, messages, json_mode=True, **kwargs)
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            last_error = exc
    raise LLMError(f"Model returned invalid JSON twice: {last_error}")


def embed(texts: list[str]) -> list[list[float]] | None:
    """Vectors for semantic search, or None when it is off or the model fails.

    None rather than an error: search still has full text, and a question
    answered by words alone is better than one not answered.
    """
    from app import embeddings

    if not texts or not embeddings.available():
        return None
    try:
        return embeddings.encode(texts)
    except Exception:
        log.exception("embedding failed; using full-text search only")
        return None


def transcribe(audio_bytes: bytes, filename: str, language: str | None = None) -> str:
    """Speech to text (Groq Whisper). Returns the transcript text."""
    s = get_settings()
    if not s.groq_api_key:
        raise LLMError("GROQ_API_KEY is not set.")
    data = {"model": s.model_stt}
    if language:
        data["language"] = language
    try:
        resp = _post(
            f"{s.llm_base_url}/audio/transcriptions",
            headers={"Authorization": f"Bearer {s.groq_api_key}"},
            files={"file": (filename, audio_bytes)},
            data=data,
            timeout=120.0,
        )
    except httpx.HTTPError as exc:
        raise LLMError(f"Transcription service unreachable: {exc}") from exc
    if resp.status_code != 200:
        raise LLMError(f"Transcription failed ({resp.status_code}): {resp.text[:300]}")
    return resp.json()["text"]
