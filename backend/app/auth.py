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


def register_user(
    company_id: UUID, *, name: str, email: str, password: str, phone: str | None = None
) -> Principal:
    """Create a user in a company, with a password."""
    email = email.strip().lower()
    user_id = uuid4()
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO users (id, company_id, name, email, phone) VALUES (%s, %s, %s, %s, %s)",
            (user_id, company_id, name, email, phone),
        )
        # Credentials live outside the tenant policies; see schema_auth.sql.
        cur.execute(
            "INSERT INTO auth_credentials (user_id, company_id, email, password_hash)"
            " VALUES (%s, %s, %s, %s)",
            (user_id, company_id, email, hash_password(password)),
        )
    return Principal(user_id=user_id, company_id=company_id, email=email, name=name)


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

    if not verify_password(password, row["password_hash"]):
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
