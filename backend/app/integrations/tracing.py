"""Model-call tracing to a self-hosted Langfuse, if configured.

Every call through app/llm.py is reported as one "generation": role, model,
input, output, latency, token usage. Sent on a background thread so a slow or
absent Langfuse never slows a reply, and failures are logged, never raised:
tracing is for us, not for the person on site.

Uses Langfuse's public ingestion API directly over httpx rather than its SDK,
to keep one HTTP client and no extra dependency.
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)


def _post(batch: list[dict]) -> None:
    s = get_settings()
    try:
        resp = httpx.post(
            f"{s.langfuse_host.rstrip('/')}/api/public/ingestion",
            auth=(s.langfuse_public_key, s.langfuse_secret_key),
            json={"batch": batch},
            timeout=10,
        )
        if resp.status_code >= 300:
            log.info("langfuse refused a trace (%s): %s", resp.status_code, resp.text[:200])
    except Exception as exc:  # noqa: BLE001 - tracing must never break a request
        log.info("langfuse unreachable: %s", exc)


def trace_generation(
    *,
    role: str,
    model: str,
    messages: Any,
    output: Any,
    started: datetime,
    ended: datetime,
    usage: dict | None = None,
    error: str | None = None,
) -> None:
    if not get_settings().langfuse_enabled:
        return
    trace_id = str(uuid.uuid4())
    now = datetime.now(UTC).isoformat()
    batch = [
        {
            "id": str(uuid.uuid4()),
            "timestamp": now,
            "type": "trace-create",
            "body": {"id": trace_id, "name": f"llm.{role}", "tags": [role]},
        },
        {
            "id": str(uuid.uuid4()),
            "timestamp": now,
            "type": "generation-create",
            "body": {
                "id": str(uuid.uuid4()),
                "traceId": trace_id,
                "name": role,
                "model": model,
                "input": messages,
                "output": output,
                "startTime": started.isoformat(),
                "endTime": ended.isoformat(),
                "usage": {
                    "input": (usage or {}).get("prompt_tokens"),
                    "output": (usage or {}).get("completion_tokens"),
                    "total": (usage or {}).get("total_tokens"),
                },
                "level": "ERROR" if error else "DEFAULT",
                "statusMessage": error,
            },
        },
    ]
    threading.Thread(target=_post, args=(batch,), daemon=True).start()
