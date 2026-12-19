"""Signing in with Clerk.

Clerk handles the parts of sign-in that are easy to get wrong: verifying an
email address, resetting a password, limiting guesses, two-step login. The
web app signs in with Clerk and sends Clerk's session token; this module
checks it and works out which Infrava user it belongs to.

What Clerk does *not* decide is who belongs to which company. Infrava is
invite-only: an admin adds a person by email first. Someone who signs up with
Clerk on their own has a verified email and nothing else, and gets a clear
"ask your admin" refusal rather than an empty account.

Checks on every token, in code rather than trusted to the client:

* signature against Clerk's published keys (RS256 only, so a token signed
  with our own HS256 secret can never be passed off as Clerk's);
* issuer is this Clerk app, and the token is in date;
* `azp`, when present, is one of the web app's own origins;
* the session is active, not pending.

The first time a Clerk account is seen, its *verified* email addresses are
matched to an Infrava user and the link is stored (`clerk_links`), so later
requests need no call to Clerk.
"""

from __future__ import annotations

import base64
import logging
from dataclasses import replace
from functools import lru_cache
from uuid import UUID

import httpx
import jwt

from app.auth import AuthError, Principal
from app.config import get_settings
from app.db.session import connection, tenant

log = logging.getLogger(__name__)

CLERK_API = "https://api.clerk.com/v1"


class NotInvited(AuthError):
    """A real, verified Clerk user whom no Infrava company has added."""


def frontend_api(publishable_key: str) -> str:
    """The Clerk app's own URL, which is encoded in its publishable key."""
    try:
        encoded = publishable_key.split("_", 2)[2]
        host = base64.b64decode(encoded + "=" * (-len(encoded) % 4)).decode().rstrip("$")
    except (IndexError, ValueError, UnicodeDecodeError) as exc:
        raise AuthError("Clerk publishable key is not valid.") from exc
    return f"https://{host}"


@lru_cache(maxsize=4)
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def signing_key(token: str):
    """The public key Clerk signed this token with. Replaced in tests."""
    issuer = frontend_api(get_settings().clerk_publishable_key)
    return _jwks_client(f"{issuer}/.well-known/jwks.json").get_signing_key_from_jwt(token).key


def verify_session_token(token: str) -> dict:
    """Check a Clerk session token and return its claims."""
    s = get_settings()
    if not s.clerk_enabled:
        raise AuthError("Invalid session.")
    try:
        claims = jwt.decode(
            token,
            signing_key(token),
            algorithms=["RS256"],
            issuer=frontend_api(s.clerk_publishable_key),
            options={"require": ["exp", "iat", "iss", "sub"], "verify_aud": False},
            leeway=5,
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Session expired. Please sign in again.") from exc
    except (jwt.PyJWTError, jwt.PyJWKClientError) as exc:
        raise AuthError("Invalid session.") from exc
    azp = claims.get("azp")
    if azp and azp not in s.cors_origin_list:
        raise AuthError("Invalid session.")
    if claims.get("sts") not in (None, "active"):
        raise AuthError("Finish signing in first.")
    return claims


def fetch_clerk_user(clerk_user_id: str) -> dict:
    """The user's record from Clerk's Backend API. Replaced in tests."""
    try:
        resp = httpx.get(
            f"{CLERK_API}/users/{clerk_user_id}",
            headers={"Authorization": f"Bearer {get_settings().clerk_secret_key}"},
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise AuthError("Could not reach Clerk. Try again in a minute.") from exc
    if resp.status_code != 200:
        log.warning("Clerk user lookup failed with HTTP %s", resp.status_code)
        raise AuthError("Invalid session.")
    return resp.json()


def verified_emails(clerk_user: dict) -> list[str]:
    """Only addresses Clerk has verified: an unverified one proves nothing."""
    return sorted(
        {
            e["email_address"].strip().lower()
            for e in clerk_user.get("email_addresses") or []
            if (e.get("verification") or {}).get("status") == "verified"
        }
    )


def _profile(company_id: UUID, user_id: UUID) -> Principal:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT name, email FROM users WHERE id = %s", (user_id,))
        row = cur.fetchone()
    if row is None:
        raise AuthError("Invalid session.")
    return Principal(user_id=user_id, company_id=company_id, email=row["email"], name=row["name"])


def principal_for(clerk_user_id: str) -> Principal:
    """The Infrava user behind a Clerk account, linking them on first sight."""
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT user_id, company_id FROM clerk_links WHERE clerk_user_id = %s",
            (clerk_user_id,),
        )
        link = cur.fetchone()
    if link:
        return _profile(link["company_id"], link["user_id"])

    emails = verified_emails(fetch_clerk_user(clerk_user_id))
    if not emails:
        raise NotInvited("Verify your email address first.")
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT user_id, company_id FROM auth_credentials WHERE lower(email) = ANY(%s)",
            (emails,),
        )
        matches = cur.fetchall()
    if not matches:
        if not get_settings().demo_signup:
            raise NotInvited(
                "Your email is not registered with any company on Infrava. "
                "Ask your company admin to add you."
            )
        principal = _new_demo(clerk_user_id, emails[0])
        if principal is not None:
            return principal
        return principal_for(clerk_user_id)  # another request made it first
    if len(matches) > 1:
        # Two Infrava users behind one Clerk account: picking one would be
        # a guess about which company's data to show.
        raise NotInvited("This sign-in matches more than one Infrava user. Contact support.")

    user_id, company_id = matches[0]["user_id"], matches[0]["company_id"]
    _link(clerk_user_id, user_id, company_id)
    return _profile(company_id, user_id)


def _new_demo(clerk_user_id: str, email: str) -> Principal | None:
    """A demo company for a visitor. None if a parallel request created it."""
    import psycopg

    from app.demo import create_demo_company

    user = fetch_clerk_user(clerk_user_id)
    name = " ".join(p for p in (user.get("first_name"), user.get("last_name")) if p).strip()
    try:
        principal = create_demo_company(email, name or email.split("@")[0])
    except psycopg.errors.UniqueViolation:
        return None
    _link(clerk_user_id, principal.user_id, principal.company_id)
    log.info("demo company created for a new sign-up")
    return principal


def _link(clerk_user_id: str, user_id: UUID, company_id: UUID) -> None:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM clerk_links WHERE user_id = %s", (user_id,))
        cur.execute(
            "INSERT INTO clerk_links (clerk_user_id, user_id, company_id) VALUES (%s, %s, %s)",
            (clerk_user_id, user_id, company_id),
        )
        cur.execute(
            "INSERT INTO audit_log (company_id, actor, action, item_type, item_id)"
            " VALUES (%s, %s, 'clerk.linked', 'user', %s)",
            (company_id, f"user:{user_id}", user_id),
        )


def read_clerk_token(token: str) -> Principal:
    return replace(principal_for(verify_session_token(token)["sub"]), verified_email=True)
