"""A visitor who signs up gets a demo company: filled in, walled off, limited.

Clerk is not called: tokens are signed with a throwaway key and Clerk's user
record is replaced, as in test_access.py.
"""

from __future__ import annotations

import base64
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import clerk, delivery
from app.approvals import decide, list_approvals
from app.auth import create_token, register_user
from app.config import get_settings
from app.db.provision import create_company
from app.db.session import database_ready, tenant
from app.main import app

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)

client = TestClient(app)
HOST = "infrava-demo-test.clerk.accounts.dev"
PUBLISHABLE = "pk_test_" + base64.b64encode(f"{HOST}$".encode()).decode().rstrip("=")
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def clerk_users(monkeypatch):
    monkeypatch.setenv("CLERK_SECRET_KEY", "sk_test_unused")
    monkeypatch.setenv("NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY", PUBLISHABLE)
    monkeypatch.setenv("DEMO_DAILY_MODEL_CALLS", "2")
    get_settings.cache_clear()
    monkeypatch.setattr(clerk, "signing_key", lambda token: KEY.public_key())
    users: dict[str, dict] = {}
    monkeypatch.setattr(clerk, "fetch_clerk_user", lambda uid: users[uid])
    yield users
    get_settings.cache_clear()


def _as(sub: str) -> dict[str, str]:
    now = int(time.time())
    token = jwt.encode(
        {"sub": sub, "iss": f"https://{HOST}", "iat": now, "exp": now + 60},
        KEY,
        algorithm="RS256",
    )
    return {"Authorization": f"Bearer {token}"}


def _visitor(users: dict, sub: str, email: str, first: str = "Priya") -> dict[str, str]:
    users[sub] = {
        "first_name": first,
        "last_name": "Shah",
        "email_addresses": [{"email_address": email, "verification": {"status": "verified"}}],
    }
    return _as(sub)


def test_a_visitor_gets_a_filled_in_demo_of_their_own(clerk_users):
    me = client.get("/auth/me", headers=_visitor(clerk_users, "u_priya", "priya@visitor.in"))
    assert me.status_code == 200, me.text
    assert me.json()["is_demo"] is True and me.json()["is_admin"] is True
    headers = _as("u_priya")

    projects = client.get("/projects", headers=headers).json()
    assert [p["name"] for p in projects] == ["Riverside - Tower B (sample)"]
    pid = projects[0]["id"]
    assert len(client.get(f"/projects/{pid}/documents", headers=headers).json()) == 2
    assert client.get(f"/projects/{pid}/drawings", headers=headers).json()[0]["drawing_number"] == (
        "S-204"
    )
    pending = client.get("/approvals", headers=headers).json()
    assert len(pending) == 1 and "Brickwork 230" in pending[0]["detail"]


def test_two_visitors_never_see_each_other(clerk_users):
    a = _visitor(clerk_users, "u_a", "a@visitor.in")
    b = _visitor(clerk_users, "u_b", "b@visitor.in")
    pa = client.get("/projects", headers=a).json()[0]["id"]
    pb = client.get("/projects", headers=b).json()[0]["id"]
    assert pa != pb
    assert client.get(f"/projects/{pa}/overview", headers=b).status_code == 404


def test_an_invited_email_joins_the_real_company_not_a_demo(clerk_users):
    cid = create_company("Real Builders")
    register_user(cid, name="Kiran", email="kiran@real.in")
    me = client.get("/auth/me", headers=_visitor(clerk_users, "u_kiran", "kiran@real.in")).json()
    assert (me["company_id"], me["is_demo"]) == (str(cid), False)


def test_an_invitation_wins_over_an_earlier_demo(clerk_users):
    """Tried the demo first, invited by their employer later: lands in the real company."""
    demo = client.get("/auth/me", headers=_visitor(clerk_users, "u_sam", "sam@builder.in")).json()
    assert demo["is_demo"] is True

    cid = create_company("Sam's Employer")
    admin = register_user(cid, name="Boss", email="boss@builder.in", password="boss-password-1")
    r = client.post(
        "/users",
        json={"name": "Sam", "email": "sam@builder.in"},
        headers={"Authorization": f"Bearer {create_token(admin)}"},
    )
    assert r.status_code == 201, r.text

    me = client.get("/auth/me", headers=_as("u_sam")).json()
    assert (me["company_id"], me["is_demo"]) == (str(cid), False)


def test_a_demo_cannot_claim_other_peoples_emails_or_numbers(clerk_users):
    headers = _visitor(clerk_users, "u_eve", "eve@visitor.in")
    me = client.get("/auth/me", headers=headers).json()
    r = client.post("/users", json={"name": "CEO", "email": "ceo@bigco.in"}, headers=headers)
    assert r.status_code == 403
    r = client.patch(f"/users/{me['user_id']}", json={"phone": "919811122233"}, headers=headers)
    assert r.status_code == 403


def test_a_demo_sends_no_email(clerk_users, monkeypatch):
    headers = _visitor(clerk_users, "u_mail", "mail@visitor.in")
    me = client.get("/auth/me", headers=headers).json()
    pid = client.get("/projects", headers=headers).json()[0]["id"]
    client.patch(f"/projects/{pid}", json={"report_recipients": ["x@else.in"]}, headers=headers)
    sent = []
    monkeypatch.setattr(delivery, "send_email", lambda *a: sent.append(a))

    approval = list_approvals(me["company_id"], status="pending")[0]
    decide(me["company_id"], approval.id, decided_by=me["user_id"], approved=True)
    assert sent == []
    with tenant(me["company_id"]) as conn, conn.cursor() as cur:
        cur.execute("SELECT status FROM daily_reports WHERE status IN ('approved', 'sent')")
        assert [r["status"] for r in cur.fetchall()] == ["approved"]


def test_a_demo_has_a_daily_limit_on_questions(clerk_users, monkeypatch):
    from app.api import projects_routes

    monkeypatch.setattr(
        projects_routes,
        "answer_question",
        lambda *a, **k: SimpleNamespace(found=False, text="not found", citations=[]),
    )
    headers = _visitor(clerk_users, "u_busy", "busy@visitor.in")
    pid = client.get("/projects", headers=headers).json()[0]["id"]
    codes = [
        client.post(
            f"/projects/{pid}/ask", json={"question": "cover?"}, headers=headers
        ).status_code
        for _ in range(3)
    ]
    assert codes[2] == 429 and 429 not in codes[:2]


def test_without_demo_signup_a_stranger_is_refused(clerk_users, monkeypatch):
    monkeypatch.setenv("DEMO_SIGNUP", "false")
    get_settings.cache_clear()
    r = client.get("/auth/me", headers=_visitor(clerk_users, "u_no", "no@visitor.in"))
    assert r.status_code == 403
