"""Model adapter. The ONLY place that talks to a model provider.

Agents ask for a *role* (router, extractor, writer, reviewer); this module maps the
role to a model id from settings. Any OpenAI-compatible endpoint works: Groq today,
a self-hosted Qwen behind vLLM tomorrow (just change LLM_BASE_URL and model ids).
"""

from __future__ import annotations

import json
from typing import Literal

import httpx

from app.config import get_settings

Role = Literal["router", "extractor", "writer", "reviewer"]


class LLMError(RuntimeError):
    pass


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
    resp = httpx.post(
        f"{s.llm_base_url}/chat/completions",
        headers={"Authorization": f"Bearer {s.groq_api_key}"},
        json=payload,
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise LLMError(f"Model call failed ({resp.status_code}): {resp.text[:300]}")
    return resp.json()["choices"][0]["message"]["content"]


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


def transcribe(audio_bytes: bytes, filename: str, language: str | None = None) -> str:
    """Speech to text (Groq Whisper). Returns the transcript text."""
    s = get_settings()
    if not s.groq_api_key:
        raise LLMError("GROQ_API_KEY is not set.")
    data = {"model": s.model_stt}
    if language:
        data["language"] = language
    resp = httpx.post(
        f"{s.llm_base_url}/audio/transcriptions",
        headers={"Authorization": f"Bearer {s.groq_api_key}"},
        files={"file": (filename, audio_bytes)},
        data=data,
        timeout=120.0,
    )
    if resp.status_code != 200:
        raise LLMError(f"Transcription failed ({resp.status_code}): {resp.text[:300]}")
    return resp.json()["text"]
