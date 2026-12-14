import pytest
from fastapi.testclient import TestClient

from app.agents.coordinator import classify
from app.agents.graph import NO_PROJECT, build_graph
from app.auth import register_user
from app.db.provision import create_company
from app.db.session import database_ready
from app.main import app

client = TestClient(app)

needs_db = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)


@pytest.fixture(scope="module")
def headers():
    """A signed-in user. /chat and /materials/reconcile both require one."""
    company_id = create_company("Shreeji Developers (routes)")
    register_user(
        company_id, name="Ananya Rao", email="routes@shreeji.in", password="site-office-2026"
    )
    token = client.post(
        "/auth/login", json={"email": "routes@shreeji.in", "password": "site-office-2026"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health():
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["app"] == "Infrava"


def test_chat_and_reconcile_refuse_anonymous_callers():
    """Both predate sign-in. Neither may be reachable without a token: with no
    company there is no tenant, and nothing downstream could be scoped."""
    assert client.post("/chat", json={"message": "hello"}).status_code == 401
    assert client.post("/materials/reconcile", json={"work": [], "stock": []}).status_code == 401


@needs_db
def test_reconcile_endpoint(headers):
    resp = client.post(
        "/materials/reconcile",
        headers=headers,
        json={
            "work": [{"activity": "RCC_M25_m3", "quantity": 10}],
            "stock": [{"material": "cement_bags", "issued": 95}],
        },
    )
    assert resp.status_code == 200
    assert resp.json()[0]["status"] == "excess"  # 95 vs 80 theoretical


def test_whatsapp_verify():
    ok = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "change-me", "hub.challenge": "42"},
    )
    assert ok.status_code == 200 and ok.text == "42"
    bad = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "42"},
    )
    assert bad.status_code == 403


def test_whatsapp_rejects_unsigned_post():
    assert client.post("/webhooks/whatsapp", json={}).status_code == 401


def _fake(intent: str, confidence: float = 0.9):
    def chat_json(role, messages, **kw):
        return {"intent": intent, "language": "hi", "summary_en": "x", "confidence": confidence}

    return chat_json


def test_low_confidence_becomes_unclear():
    d = classify("kuch", "site_engineer", chat_json=_fake("site_update", 0.4))
    assert d.intent == "unclear" and d.clarifying_question


def test_graph_routes_material_entry_to_the_report_agent():
    """A delivery is a site update, and goes where site updates go.

    It used to reach a stub that replied politely and recorded nothing. With
    no project on the state there is nothing to record against, so the reply
    asks for one -- but the route is the report agent, not the stub.
    """
    graph = build_graph()
    out = graph.invoke(
        {"message": "50 bag cement aaya, challan 1123", "sender_role": "store_keeper"},
        config={"configurable": {"thread_id": "t1", "chat_json": _fake("material_entry")}},
    )
    assert out["route"]["intent"] == "material_entry"
    assert out["reply"] == NO_PROJECT
    assert "material agent" not in out["reply"]


@needs_db
def test_llm_failure_is_503_not_500(monkeypatch, headers):
    """An unreachable or unconfigured model must not look like a server crash.

    Patched at the adapter rather than relying on GROQ_API_KEY being unset, so
    the test gives the same result on a machine that does have a key.
    """
    from app import llm

    def boom(*args, **kwargs):
        raise llm.LLMError("GROQ_API_KEY is not set.")

    monkeypatch.setattr(llm, "chat", boom)
    resp = client.post("/chat", json={"message": "slab thickness?"}, headers=headers)
    assert resp.status_code == 503
    assert "GROQ_API_KEY" in resp.json()["detail"]
