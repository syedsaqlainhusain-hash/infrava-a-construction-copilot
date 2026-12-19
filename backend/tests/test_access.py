"""Who can see and do what: Clerk sign-in, project visibility, corrections, resending.

Clerk is not called. Tokens are signed here with a throwaway RSA key, and the
two places that would reach Clerk -- its public keys and its user record --
are replaced. The verification code itself runs unchanged.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import date, datetime

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import clerk, delivery
from app.agents.report_approval import submit_for_approval
from app.agents.site_report import (
    SITE_TZ,
    build_report,
    handle_site_update,
    render_report,
    save_report,
)
from app.api import auth_routes
from app.approvals import decide, list_approvals
from app.auth import create_token, register_user
from app.config import get_settings
from app.db.provision import create_company, create_project
from app.db.session import database_ready, tenant
from app.main import app

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)

client = TestClient(app)
PASSWORD = "site-office-2026"
DAY = date(2026, 12, 3)
HOST = "infrava-test.clerk.accounts.dev"
PUBLISHABLE = "pk_test_" + base64.b64encode(f"{HOST}$".encode()).decode().rstrip("=")
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _bearer(principal) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(principal)}"}


@pytest.fixture(scope="module")
def org():
    """An admin, a site engineer and a store keeper on project A; project B has nobody."""
    cid = create_company("Shreeji Developers (access)")
    admin = register_user(cid, name="Admin", email="admin@access.in", password=PASSWORD)
    engineer = register_user(cid, name="Vikram", email="se@access.in", password=PASSWORD)
    keeper = register_user(cid, name="Raju", email="store@access.in", password=PASSWORD)
    outsider = register_user(cid, name="Meera", email="other@access.in", password=PASSWORD)
    a = create_project(cid, "Project A")
    b = create_project(cid, "Project B")
    with tenant(cid) as conn, conn.cursor() as cur:
        for user, role in ((engineer, "site_engineer"), (keeper, "store_keeper")):
            cur.execute(
                "INSERT INTO project_members (project_id, user_id, role) VALUES (%s, %s, %s)",
                (a, user.user_id, role),
            )
    return {
        "cid": cid,
        "a": a,
        "b": b,
        "admin": _bearer(admin),
        "engineer": _bearer(engineer),
        "engineer_id": engineer.user_id,
        "keeper": _bearer(keeper),
        "outsider": _bearer(outsider),
    }


# ------------------------------------------------------------ visibility


def test_people_see_only_their_projects(org):
    def names(headers):
        return [p["name"] for p in client.get("/projects", headers=headers).json()]

    assert names(org["admin"]) == ["Project A", "Project B"]
    assert names(org["engineer"]) == ["Project A"]
    assert names(org["outsider"]) == []


def test_a_project_you_are_not_on_looks_like_one_that_does_not_exist(org):
    for path in ("overview", "documents", "materials/stock", "members"):
        assert (
            client.get(f"/projects/{org['b']}/{path}", headers=org["engineer"]).status_code == 404
        )
    assert client.get(f"/projects/{org['a']}/overview", headers=org["outsider"]).status_code == 404
    assert client.get(f"/projects/{org['a']}/overview", headers=org["engineer"]).status_code == 200


def test_store_keepers_cannot_upload_or_submit(org):
    r = client.post(
        f"/projects/{org['a']}/documents",
        headers=org["keeper"],
        data={"doc_type": "spec"},
        files={"file": ("spec.txt", b"5.1 Concrete grade M25", "text/plain")},
    )
    assert r.status_code == 403
    r = client.post(f"/projects/{org['a']}/reports/{DAY.isoformat()}/submit", headers=org["keeper"])
    assert r.status_code == 403


def test_approvals_for_hidden_projects_are_not_listed(org):
    submit_for_approval(org["cid"], org["b"], DAY, draft="B's report")
    assert [a["detail"] for a in client.get("/approvals", headers=org["admin"]).json()] == [
        "B's report"
    ]
    assert client.get("/approvals", headers=org["engineer"]).json() == []
    approval_id = list_approvals(org["cid"], project_id=org["b"])[0].id
    assert client.get(f"/approvals/{approval_id}", headers=org["engineer"]).status_code == 404


# ------------------------------------------------------------ corrections


def _update(org, text: str, extracted: dict, hour: int):
    handle_site_update(
        org["cid"],
        org["a"],
        text=text,
        when=datetime(2026, 12, 3, hour, 0, tzinfo=SITE_TZ),
        chat_json_fn=lambda *a, **k: extracted,
        chat_fn=lambda *a, **k: "",
    )


def test_a_wrong_entry_is_corrected_at_the_source(org):
    """'280 bags' read for 28: the report, the stock and the history all follow."""
    pid, day = org["a"], DAY.isoformat()
    _update(
        org,
        "cement 280 bags issued",
        {
            "materials": [
                {"material": "Cement", "movement": "issued", "quantity": 280, "unit": "bag"}
            ]
        },
        10,
    )
    updates = client.get(f"/projects/{pid}/reports/{day}/updates", headers=org["engineer"]).json()
    target = next(u for u in updates if "280" in u["text"])

    fixed = {
        "materials": [{"material": "Cement", "movement": "issued", "quantity": 28, "unit": "bag"}]
    }
    body = {"extracted": fixed, "reason": "Typo on site: 28 bags, not 280"}
    assert (
        client.patch(
            f"/projects/{pid}/updates/{target['id']}", json=body, headers=org["keeper"]
        ).status_code
        == 403
    )
    r = client.patch(f"/projects/{pid}/updates/{target['id']}", json=body, headers=org["engineer"])
    assert r.status_code == 200, r.text

    report = client.get(f"/projects/{pid}/reports/{day}", headers=org["engineer"]).json()
    assert [(m["material"], m["quantity"]) for m in report["data"]["materials"]] == [("Cement", 28)]
    moves = client.get(f"/projects/{pid}/materials/movements", headers=org["engineer"]).json()
    assert [float(m["quantity"]) for m in moves if m["material"] == "Cement"] == [28]

    with tenant(org["cid"]) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT before, after, reason FROM site_update_corrections WHERE update_id = %s",
            (target["id"],),
        )
        history = cur.fetchone()
    assert history["before"]["materials"][0]["quantity"] == 280
    assert history["after"]["materials"][0]["quantity"] == 28
    assert history["reason"] == body["reason"]


def test_an_entry_can_be_left_out_and_put_back(org):
    pid, day = org["a"], DAY.isoformat()
    pour = {"work_done": [{"activity": "PCC", "quantity": 7, "unit": "m3"}]}
    _update(org, "PCC 7 cum (sent twice by mistake)", pour, 11)
    target = next(
        u
        for u in client.get(
            f"/projects/{pid}/reports/{day}/updates", headers=org["engineer"]
        ).json()
        if "sent twice" in u["text"]
    )
    url = f"/projects/{pid}/updates/{target['id']}"
    r = client.patch(url, json={"exclude": True, "reason": "Duplicate"}, headers=org["engineer"])
    assert r.status_code == 200
    work = client.get(f"/projects/{pid}/reports/{day}", headers=org["engineer"]).json()["data"]
    assert not any(w["activity"] == "PCC" for w in work["work_done"])

    back = {"extracted": pour, "reason": "Not a duplicate after all"}
    assert client.patch(url, json=back, headers=org["engineer"]).status_code == 200
    work = client.get(f"/projects/{pid}/reports/{day}", headers=org["engineer"]).json()["data"]
    assert any(w["activity"] == "PCC" for w in work["work_done"])


def test_an_approved_day_cannot_be_changed_underneath(org, monkeypatch):
    pid, day = org["a"], DAY.isoformat()
    monkeypatch.setattr(delivery, "send_email", lambda *a: None)
    draft = render_report(build_report(org["cid"], pid, DAY), project_name="A", on_date=DAY)
    submit_for_approval(org["cid"], pid, DAY, draft=draft)
    approval = list_approvals(org["cid"], project_id=pid)[0]
    decide(org["cid"], approval.id, decided_by=org["engineer_id"], approved=True)

    target = client.get(f"/projects/{pid}/reports/{day}/updates", headers=org["engineer"]).json()[0]
    r = client.patch(
        f"/projects/{pid}/updates/{target['id']}",
        json={"exclude": True, "reason": "too late"},
        headers=org["engineer"],
    )
    assert r.status_code == 409


def test_an_approved_report_can_be_sent_again_with_the_approved_text(org, monkeypatch):
    pid, day = org["a"], DAY.isoformat()
    sent = []
    monkeypatch.setattr(
        delivery, "send_email", lambda to, subject, body, pdf: sent.append((to, body))
    )
    url = f"/projects/{pid}/reports/{day}/send"
    # No recipients yet: stays approved, and says why.
    r = client.post(url, headers=org["engineer"])
    assert (r.status_code, r.json()["status"]) == (200, "approved")
    assert "no report recipients" in r.json()["message"]

    client.patch(
        f"/projects/{pid}", json={"report_recipients": ["pm@client.in"]}, headers=org["admin"]
    )
    assert client.post(url, headers=org["keeper"]).status_code == 403
    r = client.post(url, headers=org["engineer"])
    assert r.json()["status"] == "sent"
    approved_text = list_approvals(org["cid"], status="approved", project_id=pid)[0].detail
    assert sent == [(["pm@client.in"], approved_text)]


def test_an_unapproved_report_cannot_be_sent(org):
    """A draft, or one awaiting approval, does not go out; no report at all is a 404."""
    url = f"/projects/{org['b']}/reports/{{}}/send"
    assert client.post(url.format("2026-12-01"), headers=org["admin"]).status_code == 404
    save_report(org["cid"], org["b"], DAY, build_report(org["cid"], org["b"], DAY))
    assert client.post(url.format(DAY.isoformat()), headers=org["admin"]).status_code == 409


# ---------------------------------------------------------------- Clerk


@pytest.fixture
def clerk_on(monkeypatch):
    monkeypatch.setenv("CLERK_SECRET_KEY", "sk_test_unused")
    monkeypatch.setenv("NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY", PUBLISHABLE)
    get_settings.cache_clear()
    monkeypatch.setattr(clerk, "signing_key", lambda token: KEY.public_key())
    users: dict[str, dict] = {}
    monkeypatch.setattr(clerk, "fetch_clerk_user", lambda uid: users[uid])
    yield users
    get_settings.cache_clear()


def _clerk_token(sub: str, *, key=KEY, **claims) -> dict[str, str]:
    now = int(time.time())
    payload = {"sub": sub, "iss": f"https://{HOST}", "iat": now, "nbf": now, "exp": now + 60}
    payload.update(claims)
    token = jwt.encode(payload, key, algorithm="RS256", headers={"kid": "k1"})
    return {"Authorization": f"Bearer {token}"}


def _clerk_user(*emails: tuple[str, str]) -> dict:
    return {
        "email_addresses": [
            {"email_address": e, "verification": {"status": status}} for e, status in emails
        ]
    }


def test_a_verified_invited_email_signs_in_and_is_linked(org, clerk_on):
    clerk_on["user_se"] = _clerk_user(("SE@access.in", "verified"))
    me = client.get("/auth/me", headers=_clerk_token("user_se"))
    assert me.status_code == 200, me.text
    assert me.json()["email"] == "se@access.in"
    # Linked: later requests no longer ask Clerk who this is.
    del clerk_on["user_se"]
    names = [p["name"] for p in client.get("/projects", headers=_clerk_token("user_se")).json()]
    assert names == ["Project A"]


def test_an_unverified_or_uninvited_email_gets_nothing(org, clerk_on, monkeypatch):
    """With demo sign-up off; with it on, a stranger gets a demo (test_demo.py)."""
    monkeypatch.setenv("DEMO_SIGNUP", "false")
    get_settings.cache_clear()
    clerk_on["user_unverified"] = _clerk_user(("admin@access.in", "unverified"))
    r = client.get("/projects", headers=_clerk_token("user_unverified"))
    assert r.status_code == 403
    clerk_on["user_stranger"] = _clerk_user(("someone@gmail.com", "verified"))
    r = client.get("/projects", headers=_clerk_token("user_stranger"))
    assert (r.status_code, "Ask your company admin" in r.json()["detail"]) == (403, True)


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: _clerk_token("user_se", key=OTHER_KEY), id="wrong key"),
        pytest.param(
            lambda: _clerk_token("user_se", iss="https://evil.example"), id="wrong issuer"
        ),
        pytest.param(lambda: _clerk_token("user_se", exp=int(time.time()) - 60), id="expired"),
        pytest.param(
            lambda: _clerk_token("user_se", azp="https://evil.example"), id="wrong origin"
        ),
        pytest.param(lambda: _clerk_token("user_se", sts="pending"), id="pending session"),
    ],
)
def test_bad_clerk_tokens_are_refused(org, clerk_on, token):
    clerk_on["user_se"] = _clerk_user(("se@access.in", "verified"))
    assert client.get("/projects", headers=token()).status_code == 401


def test_a_token_signed_with_our_secret_cannot_pose_as_clerk(org, clerk_on):
    """HS256 with JWT_SECRET claiming to be RS256 must not get through."""

    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    now = int(time.time())
    claims = {"sub": "user_se", "iss": f"https://{HOST}", "iat": now, "exp": now + 60}
    signing_input = f"{part({'alg': 'RS256', 'typ': 'JWT'})}.{part(claims)}"
    signature = hmac.new(
        get_settings().jwt_secret.encode(), signing_input.encode(), hashlib.sha256
    ).digest()
    forged = f"{signing_input}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"
    assert client.get("/projects", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_clerk_tokens_are_refused_when_clerk_is_off(org):
    assert client.get("/projects", headers=_clerk_token("user_se")).status_code == 401


# ------------------------------------------------------------ passwords


def test_people_without_a_password_cannot_password_login(org):
    register_user(org["cid"], name="Telegram only", email="tg-only@access.in")
    r = client.post(
        "/auth/login", json={"email": "tg-only@access.in", "password": "anything-at-all"}
    )
    assert r.status_code == 401


def test_password_guessing_is_limited(org, monkeypatch):
    monkeypatch.setattr(auth_routes, "_failures", type(auth_routes._failures)(auth_routes.deque))
    bad = {"email": "admin@access.in", "password": "wrong-password"}
    codes = [client.post("/auth/login", json=bad).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    good = {"email": "admin@access.in", "password": PASSWORD}
    assert client.post("/auth/login", json=good).status_code == 429, "locked even when right"


def test_password_login_can_be_switched_off(org, monkeypatch):
    monkeypatch.setenv("ALLOW_PASSWORD_LOGIN", "false")
    get_settings.cache_clear()
    try:
        r = client.post("/auth/login", json={"email": "admin@access.in", "password": PASSWORD})
        assert r.status_code == 403
        assert client.get("/projects", headers=org["admin"]).status_code == 401
    finally:
        monkeypatch.delenv("ALLOW_PASSWORD_LOGIN")
        get_settings.cache_clear()
