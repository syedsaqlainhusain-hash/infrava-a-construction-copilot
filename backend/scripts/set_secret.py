"""Put a secret into .env without it appearing on screen or in any chat.

    python -m scripts.set_secret CLERK_SECRET_KEY
    python -m scripts.set_secret TELEGRAM_BOT_TOKEN

Paste the value when asked (nothing is shown as you paste) and press Enter.
It is checked before anything is written: dashboards show secrets as dots
while hidden, and copying those dots is the usual way a key ends up wrong.
The line in .env is replaced, or added if it is not there.
"""

from __future__ import annotations

import getpass
import re
import sys
from pathlib import Path

ENV = Path(__file__).resolve().parents[2] / ".env"

# What each known secret looks like. Unknown names only get the dots check.
SHAPES = {
    "CLERK_SECRET_KEY": (r"sk_(test|live)_[A-Za-z0-9]{20,}", "starts with sk_test_ or sk_live_"),
    "TELEGRAM_BOT_TOKEN": (r"\d{6,12}:[A-Za-z0-9_-]{30,}", "looks like 123456789:AA..."),
    "GROQ_API_KEY": (r"gsk_[A-Za-z0-9]{20,}", "starts with gsk_"),
}


def check(name: str, value: str) -> str | None:
    """Why the value is wrong, or None if it looks right."""
    if not value:
        return "Nothing was pasted."
    if re.search(r"[•*·…●]", value):
        return (
            "That is the hidden version (dots), not the key. In the dashboard, click the "
            "eye icon or the copy button next to the key, then paste again."
        )
    if re.search(r"\s", value):
        return "The value contains spaces or line breaks; copy only the key."
    shape = SHAPES.get(name)
    if shape and not re.fullmatch(shape[0], value):
        return f"That does not look like a {name}: it {shape[1]}."
    return None


def verify_clerk(value: str) -> str | None:
    """Ask Clerk whether it accepts the key. Returns a problem, or None."""
    import httpx
    import truststore

    truststore.inject_into_ssl()
    try:
        resp = httpx.get(
            "https://api.clerk.com/v1/jwks",
            headers={"Authorization": f"Bearer {value}"},
            timeout=20,
        )
    except httpx.HTTPError as exc:
        return f"Could not reach Clerk to check the key ({type(exc).__name__})."
    if resp.status_code != 200:
        return f"Clerk refused this key (HTTP {resp.status_code}). Copy it again."
    return None


def write(name: str, value: str) -> None:
    text = ENV.read_text(encoding="utf-8-sig") if ENV.exists() else ""
    line = f"{name}={value}"
    pattern = re.compile(rf"^{re.escape(name)}=.*$", re.MULTILINE)
    if pattern.search(text):
        text = pattern.sub(lambda _: line, text, count=1)
    else:
        text = text + ("" if text.endswith("\n") or not text else "\n") + line + "\n"
    ENV.write_text(text, encoding="utf-8")


def main(name: str) -> None:
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
        sys.exit("Give the setting's name in capitals, e.g. CLERK_SECRET_KEY.")
    value = getpass.getpass(f"Paste {name} (it will not be shown), then press Enter: ").strip()
    problem = check(name, value)
    if problem is None and name == "CLERK_SECRET_KEY":
        problem = verify_clerk(value)
    if problem:
        sys.exit(f"Not saved. {problem}")
    write(name, value)
    print(f"Saved {name} to .env ({len(value)} characters, ending ...{value[-4:]}).")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
