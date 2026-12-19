"""Passwords and sessions.

Password hashing uses scrypt from the standard library. It is memory-hard, so
a stolen database is expensive to attack offline, and it needs no third-party
dependency -- which matters for rule 7, and means one less package in the
supply chain for something this sensitive.

What is deliberately NOT done here:

- Passwords are never logged, never returned, and never compared with `==`.
  Verification goes through compare_digest so that the time taken does not
  reveal how much of the hash matched.
- A wrong email and a wrong password produce the same error and take the same
  work, so the API cannot be used to discover who has an account.
- The token carries the user's company. Nothing downstream accepts a
  company_id from the client; it comes from the signed token or not at all,
  which is what keeps tenant isolation from depending on a request body.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt

from app.config import get_settings
from app.db.session import connection, tenant

log = logging.getLogger(__name__)

# scrypt parameters. n=2**15 keeps a single hash near a tenth of a second on a
# laptop: unnoticeable at sign-in, expensive in bulk.
_SCRYPT_N = 2**15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_BYTES = 16
# 128 * n * r is about 32 MiB here, which is just over OpenSSL's default cap,
# so the limit has to be raised explicitly. Needing the memory is the point:
# it is what makes bulk cracking expensive.
_SCRYPT_MAXMEM = 96 * 1024 * 1024

TOKEN_ALGORITHM = "HS256"


class AuthError(Exception):
    """Sign-in failed. The message is deliberately vague."""


@dataclass(frozen=True)
class Principal:
    """Who is making the request."""

    user_id: UUID
    company_id: UUID
    email: str
    name: str
    # Set only when Clerk vouched for the address on this very request.
    verified_email: bool = False


def hash_password(password: str) -> str:
    """Hash a password for storage. Returns salt and hash, base64, dollar-separated."""
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    salt = os.urandom(_SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM,
    )
    return f"scrypt${urlsafe_b64encode(salt).decode()}${urlsafe_b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    """Check a password against a stored hash, in constant time."""
    try:
        scheme, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = urlsafe_b64decode(salt_b64)
        expected = urlsafe_b64decode(digest_b64)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM,
    )
    return hmac.compare_digest(candidate, expected)


# A hash of a value nobody knows. Verifying against it when an email does not
# exist makes a missing account cost the same as a wrong password, so response
# time does not reveal which it was.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(32))


def _signing_key() -> str:
    key = get_settings().jwt_secret
    if not key:
        raise AuthError("JWT_SECRET is not set; sign-in is disabled")
    return key


def create_token(principal: Principal, *, expires_in: timedelta | None = None) -> str:
    """Issue a signed session token."""
    settings = get_settings()
    lifetime = expires_in or timedelta(minutes=settings.jwt_minutes)
    now = datetime.now(UTC)
    payload = {
        "sub": str(principal.user_id),
        "company_id": str(principal.company_id),
        "email": principal.email,
        "name": principal.name,
        "iat": now,
        "exp": now + lifetime,
    }
    return jwt.encode(payload, _signing_key(), algorithm=TOKEN_ALGORITHM)


def read_token(token: str) -> Principal:
    """Verify a session token and return who it belongs to."""
    try:
        payload = jwt.decode(token, _signing_key(), algorithms=[TOKEN_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Session expired. Please sign in again.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("Invalid session.") from exc
    return Principal(
        user_id=UUID(payload["sub"]),
        company_id=UUID(payload["company_id"]),
        email=payload.get("email", ""),
        name=payload.get("name", ""),
    )


def normalize_phone(phone: str | None) -> str | None:
    """Digits only, country code first: the form WhatsApp sends in `from`.

    A ten-digit Indian mobile number gets 91 in front. Anything else must
    already carry its country code; guessing one would register a stranger.
    """
    if phone is None:
        return None
    digits = "".join(ch for ch in phone if ch.isdigit())
    if not digits:
        return None
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        digits = "91" + digits
    if not 11 <= len(digits) <= 15:
        raise ValueError("phone must be a mobile number with its country code")
    return digits


def set_phone(company_id: UUID, user_id: UUID, phone: str | None) -> str | None:
    """Set a user's phone and keep the WhatsApp directory in step with it."""
    digits = normalize_phone(phone)
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET phone = %s WHERE id = %s", (digits, user_id))
        # The directory sits outside the tenant policies (see
        # schema_platform.sql), so it is only ever written here, after the
        # user row above has been found under this company's policy.
        if cur.rowcount != 1:
            raise ValueError("user not found")
        cur.execute("DELETE FROM phone_directory WHERE user_id = %s", (user_id,))
        if digits:
            cur.execute(
                "INSERT INTO phone_directory (phone, user_id, company_id) VALUES (%s, %s, %s)",
                (digits, user_id, company_id),
            )
    return digits


def register_user(
    company_id: UUID,
    *,
    name: str,
    email: str,
    password: str | None = None,
    phone: str | None = None,
    is_admin: bool | None = None,
) -> Principal:
    """Create a user in a company, with a password.

    `is_admin=None` makes the first user of a company its admin, so a new
    company always has someone who can add the rest. Without a password the
    person signs in with Clerk, or uses only Telegram.
    """
    email = email.strip().lower()
    digits = normalize_phone(phone)
    user_id = uuid4()
    with tenant(company_id) as conn, conn.cursor() as cur:
        if is_admin is None:
            cur.execute("SELECT 1 FROM users LIMIT 1")
            is_admin = cur.fetchone() is None
        cur.execute(
            "INSERT INTO users (id, company_id, name, email, phone, is_admin)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (user_id, company_id, name, email, digits, is_admin),
        )
        # Credentials live outside the tenant policies; see schema_auth.sql.
        cur.execute(
            "INSERT INTO auth_credentials (user_id, company_id, email, password_hash)"
            " VALUES (%s, %s, %s, %s)",
            (user_id, company_id, email, hash_password(password) if password else None),
        )
        if digits:
            cur.execute(
                "INSERT INTO phone_directory (phone, user_id, company_id) VALUES (%s, %s, %s)",
                (digits, user_id, company_id),
            )
    return Principal(user_id=user_id, company_id=company_id, email=email, name=name)


def set_password(company_id: UUID, user_id: UUID, password: str) -> None:
    """Replace a user's password. The user must belong to `company_id`."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM users WHERE id = %s", (user_id,))
        if cur.fetchone() is None:
            raise ValueError("user not found")
        cur.execute(
            "UPDATE auth_credentials SET password_hash = %s WHERE user_id = %s AND company_id = %s",
            (hash_password(password), user_id, company_id),
        )


def _digits(phone: str) -> str:
    return "".join(ch for ch in phone if ch.isdigit())


def lookup_phone(phone: str) -> tuple[UUID, UUID] | None:
    """(company_id, user_id) for the number a message came from, or None.

    Unscoped by necessity, like authenticate(): the company is the answer.

    Compared exactly as the channel gives it, country code included. Running
    it through normalize_phone would put 91 in front of a ten-digit foreign
    number (65 9123 4567) and turn it into some Indian colleague's.
    """
    digits = _digits(phone)
    if not digits:
        return None
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT company_id, user_id FROM phone_directory WHERE phone = %s", (digits,))
        row = cur.fetchone()
    return (row["company_id"], row["user_id"]) if row else None


def link_telegram(telegram_user_id: int, phone: str) -> str | None:
    """Link a Telegram account to the profile holding `phone`. Returns their name.

    The caller must have checked that the number is the sender's own. None
    means no profile has that number.
    """
    who = lookup_phone(phone)
    if who is None:
        return None
    company_id, user_id = who
    with tenant(company_id) as conn, conn.cursor() as cur:
        # One account per person and one person per account: a new link
        # replaces either side's old one.
        cur.execute(
            "DELETE FROM telegram_links WHERE telegram_user_id = %s OR user_id = %s",
            (telegram_user_id, user_id),
        )
        cur.execute(
            "INSERT INTO telegram_links (telegram_user_id, user_id, phone) VALUES (%s, %s, %s)",
            (telegram_user_id, user_id, _digits(phone)),
        )
        cur.execute(
            "INSERT INTO audit_log (company_id, actor, action, item_type, item_id)"
            " VALUES (%s, %s, 'telegram.linked', 'user', %s)",
            (company_id, f"user:{user_id}", user_id),
        )
        cur.execute("SELECT name FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()["name"]


def lookup_telegram(telegram_user_id: int) -> tuple[UUID, UUID] | None:
    """(company_id, user_id) for a linked Telegram account, or None.

    Joined to phone_directory on the number it was linked with, so changing or
    removing that number in Infrava ends access here too.
    """
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT d.company_id, d.user_id FROM telegram_links t"
            " JOIN phone_directory d ON d.phone = t.phone AND d.user_id = t.user_id"
            " WHERE t.telegram_user_id = %s",
            (telegram_user_id,),
        )
        row = cur.fetchone()
    return (row["company_id"], row["user_id"]) if row else None


def authenticate(email: str, password: str) -> Principal:
    """Check an email and password. Raises AuthError on any failure."""
    email = email.strip().lower()

    # Step one, unscoped: credentials only. `users` cannot be read here -- it
    # is under row-level security and no tenant is known yet. That is the
    # whole reason credentials are a separate table.
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT user_id, company_id, email, password_hash"
            " FROM auth_credentials WHERE lower(email) = %s",
            (email,),
        )
        row = cur.fetchone()

    if row is None:
        # Spend the same effort as a real check, then fail identically.
        verify_password(password, _DUMMY_HASH)
        raise AuthError("Incorrect email or password.")

    stored = row["password_hash"]
    # No password on record (a Clerk or Telegram-only user) fails exactly like
    # a wrong one, after the same amount of work.
    if not verify_password(password, stored or _DUMMY_HASH) or not stored:
        raise AuthError("Incorrect email or password.")

    # Step two, scoped: now the company is known, the profile can be read.
    with tenant(row["company_id"]) as conn, conn.cursor() as cur:
        cur.execute("SELECT name FROM users WHERE id = %s", (row["user_id"],))
        user = cur.fetchone()

    return Principal(
        user_id=row["user_id"],
        company_id=row["company_id"],
        email=row["email"],
        name=user["name"] if user else "",
    )
