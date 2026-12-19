"""The rest of the backend, end to end against the database.

Reconciliation from recorded data, store entries, norms, plan and BOQ import,
the drawing register, roles, delivery after approval, and WhatsApp. No model
or Meta call is made: the model is replaced by fixed extractions and WhatsApp
by a recorder, so every expected number below is worked out by hand.
"""

from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.agents.site_report import SITE_TZ, handle_site_update
from app.auth import lookup_phone, register_user
from app.db.provision import create_company
from app.db.session import database_ready, tenant
from app.main import app

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)

client = TestClient(app)
PASSWORD = "site-office-2026"
DAY = date(2026, 12, 9)


def _login(email: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _extractor(payload: dict):
    def fake(role, messages, **kwargs):
        return payload

    return fake


def _noon(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 12, 0, tzinfo=SITE_TZ)


@pytest.fixture(scope="module")
def world():
    """A company with an admin, a store keeper, a site engineer and a project."""
    company_id = create_company("Shreeji Developers (platform)")
    admin = register_user(
        company_id, name="Ananya Rao", email="admin@plat.in", password=PASSWORD, phone="98200 11111"
    )
    h_admin = _login("admin@plat.in")
    project = client.post("/projects", json={"name": "Riverside C"}, headers=h_admin).json()

    store = client.post(
        "/users",
        json={
            "name": "Raju",
            "email": "store@plat.in",
            "password": PASSWORD,
            "phone": "+91 98200 22222",
        },
        headers=h_admin,
    )
    assert store.status_code == 201, store.text
    engineer = client.post(
        "/users",
        json={"name": "Vikram", "email": "se@plat.in", "password": PASSWORD},
        headers=h_admin,
    ).json()
    for uid, role in ((store.json()["id"], "store_keeper"), (engineer["id"], "site_engineer")):
        r = client.put(
            f"/projects/{project['id']}/members/{uid}", json={"role": role}, headers=h_admin
        )
        assert r.status_code == 200, r.text
    return {
        "company_id": company_id,
        "admin_id": admin.user_id,
        "project_id": project["id"],
        "admin": h_admin,
        "store": _login("store@plat.in"),
        "store_id": store.json()["id"],
        "engineer": _login("se@plat.in"),
    }


# ------------------------------------------------------------- people


def test_first_user_is_admin_and_others_are_not(world):
    me = client.get("/auth/me", headers=world["admin"]).json()
    assert me["is_admin"] is True
    assert me["phone"] == "919820011111"
    assert client.get("/auth/me", headers=world["store"]).json()["is_admin"] is False


def test_only_admins_add_users_and_projects(world):
    r = client.post(
        "/users",
        json={"name": "X", "email": "x@plat.in", "password": PASSWORD},
        headers=world["store"],
    )
    assert r.status_code == 403
    assert client.post("/projects", json={"name": "Y"}, headers=world["store"]).status_code == 403


def test_people_cannot_make_themselves_admin(world):
    r = client.patch(f"/users/{world['store_id']}", json={"is_admin": True}, headers=world["store"])
    assert r.status_code == 403


def test_the_last_admin_cannot_be_removed(world):
    r = client.patch(
        f"/users/{world['admin_id']}", json={"is_admin": False}, headers=world["admin"]
    )
    assert r.status_code == 409


def test_phone_numbers_find_their_company(world):
    assert lookup_phone("919820022222") == (world["company_id"], _uuid(world["store_id"]))
    assert lookup_phone("+91 98200 22222") is not None
    assert lookup_phone("919999999999") is None


def _uuid(s):
    from uuid import UUID

    return UUID(s)


# ------------------------------------------------------ norms and store


def test_norms_need_a_planner(world):
    body = {
        "norms": [
            {
                "activity": "RCC M25",
                "material": "Cement",
                "qty_per_unit": 8,
                "unit": "bag",
                "work_unit": "m3",
            }
        ]
    }
    pid = world["project_id"]
    assert (
        client.put(f"/projects/{pid}/norms", json=body, headers=world["store"]).status_code == 403
    )


def test_norms_import_from_csv_and_upsert(world):
    pid = world["project_id"]
    csv = (
        b"Activity,Aliases,Material,Qty per unit,Unit,Work unit,Source\n"
        b"RCC M25,slab casting; slab pour,Cement,8,bag,m3,Mix design MD-07\n"
        b"RCC M25,,Sand,0.42,m3,m3,Mix design MD-07\n"
    )
    r = client.post(
        f"/projects/{pid}/norms/import",
        headers=world["admin"],
        files={"file": ("norms.csv", csv, "text/csv")},
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"saved": 2}
    # Re-importing replaces rather than duplicates.
    client.post(
        f"/projects/{pid}/norms/import",
        headers=world["admin"],
        files={"file": ("norms.csv", csv, "text/csv")},
    )
    norms = client.get(f"/projects/{pid}/norms", headers=world["admin"]).json()
    assert len(norms) == 2
    cement = next(n for n in norms if n["material"] == "Cement")
    assert cement["aliases"] == ["slab casting", "slab pour"]


def test_an_incomplete_norm_file_imports_nothing(world):
    pid = world["project_id"]
    bad = b"Activity,Material,Qty per unit,Unit\nBrickwork,Bricks,about 500,nos\n"
    r = client.post(
        f"/projects/{pid}/norms/import",
        headers=world["admin"],
        files={"file": ("bad.csv", bad, "text/csv")},
    )
    assert r.status_code == 422
    assert "row 2" in r.json()["detail"]


def test_reconciliation_from_site_updates_and_store_entries(world):
    """30 m3 poured under an alias -> cement needed 240 bags; issued 260 -> +8.33 % excess.

    Opening count 50 bags (day before), received 300, closing count 90:
    the store's count says 50 + 300 - 90 = 260, which matches the issues.
    Sand: needed 30 x 0.42 = 12.6 m3, nothing issued -> no_actual.
    """
    cid, pid = world["company_id"], world["project_id"]
    handle_site_update(
        cid,
        pid,
        text="Slab pour L4 done 30 cum, cement 260 bags issued",
        when=_noon(DAY),
        chat_json_fn=_extractor(
            {
                "work_done": [
                    {"activity": "Slab pour", "location": "L4", "quantity": 30, "unit": "cum"}
                ],
                "materials": [
                    {"material": "Cement", "movement": "issued", "quantity": 260, "unit": "bags"}
                ],
            }
        ),
        chat_fn=lambda *a, **k: "",
    )
    entries = [
        {
            "movement": "stock_count",
            "material": "Cement",
            "quantity": 50,
            "unit": "bag",
            "on_date": (DAY - timedelta(days=1)).isoformat(),
        },
        {
            "movement": "received",
            "material": "Cement",
            "quantity": 300,
            "unit": "bag",
            "on_date": DAY.isoformat(),
            "challan_no": "CH-77",
        },
        {
            "movement": "stock_count",
            "material": "Cement",
            "quantity": 90,
            "unit": "bag",
            "on_date": DAY.isoformat(),
        },
    ]
    r = client.post(f"/projects/{pid}/materials/movements", json=entries, headers=world["store"])
    assert r.status_code == 201, r.text

    r = client.post(
        f"/projects/{pid}/materials/reconcile",
        json={"date_from": DAY.isoformat(), "date_to": DAY.isoformat()},
        headers=world["engineer"],
    )
    assert r.status_code == 200, r.text
    run = r.json()
    lines = {x["material"]: x for x in run["result"]["lines"]}
    cement = lines["Cement"]
    assert cement["theoretical"] == 240
    assert cement["basis"] == "stock_count"
    assert (cement["opening"], cement["received"], cement["closing"]) == (50, 300, 90)
    assert cement["actual"] == 260
    assert cement["variance_pct"] == 8.33
    assert cement["status"] == "excess"
    assert lines["Sand"]["status"] == "no_actual"
    assert lines["Sand"]["theoretical"] == 12.6
    assert run["result"]["flagged"] == 1
    assert "Check these" in run["text"]

    # The run is stored and can be read back unchanged.
    runs = client.get(f"/projects/{pid}/materials/reconciliations", headers=world["admin"]).json()
    again = client.get(
        f"/projects/{pid}/materials/reconciliations/{runs[0]['id']}", headers=world["admin"]
    ).json()
    assert again["result"] == run["result"]

    stock = client.get(
        f"/projects/{pid}/materials/stock",
        params={"as_of": DAY.isoformat()},
        headers=world["admin"],
    ).json()
    assert {s["material"]: s["balance"] for s in stock}["Cement"] == 90


def test_store_keepers_cannot_delete_site_update_entries(world):
    pid = world["project_id"]
    moves = client.get(f"/projects/{pid}/materials/movements", headers=world["store"]).json()
    from_site = next(m for m in moves if m["source"] == "site_update")
    r = client.delete(
        f"/projects/{pid}/materials/movements/{from_site['id']}", headers=world["store"]
    )
    assert r.status_code == 404


# ------------------------------------------------------- plan, BOQ, drawings


def test_plan_import_feeds_the_daily_report(world):
    pid = world["project_id"]
    csv = f"Date,Activity,Planned qty,Unit\n{DAY.isoformat()},Slab pour,40,m3\n".encode()
    r = client.post(
        f"/projects/{pid}/plan/import",
        headers=world["admin"],
        files={"file": ("plan.csv", csv, "text/csv")},
    )
    assert r.status_code == 200, r.text
    report = client.get(f"/projects/{pid}/reports/{DAY.isoformat()}", headers=world["admin"]).json()
    row = report["data"]["against_plan"][0]
    # 30 achieved of 40 planned: -25 %, beyond the 20 % line -> behind.
    assert (row["achieved"], row["planned"], row["variance_pct"], row["behind"]) == (
        30,
        40,
        -25.0,
        True,
    )


def _boq_xlsx() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Civil"
    ws.append(["Riverside C - Bill of Quantities"])
    ws.append([])
    ws.append(["Item No", "Description of Item", "Unit", "Qty", "Rate", "Amount"])
    ws.append(["", "SUBSTRUCTURE", "", "", "", ""])
    ws.append(["1.1", "PCC M15 below footings", "cum", 42.5, 5600, 238000])
    ws.append(["1.2", "RCC M25 in footings", "cum", 118, 7450.5, 879159])
    ws.append(["", "Sub-total", "", "", "", 1117159])
    ws.append(["1.3", "Reinforcement Fe500D", "MT", 14.25, 68000, None])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_boq_upload_reads_items_exactly(world):
    pid = world["project_id"]
    r = client.post(
        f"/projects/{pid}/documents",
        headers=world["admin"],
        data={"doc_type": "boq", "title": "BOQ Civil"},
        files={
            "file": (
                "boq.xlsx",
                _boq_xlsx(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["boq_items"] == 3  # heading and sub-total rows are not items
    items = client.get(f"/projects/{pid}/boq", headers=world["admin"]).json()
    rcc = next(i for i in items if i["item_code"] == "1.2")
    assert float(rcc["quantity"]) == 118 and float(rcc["rate_inr"]) == 7450.5
    summary = client.get(f"/projects/{pid}/boq/summary", headers=world["admin"]).json()
    # 238000 + 879159 = 1117159; item 1.3 has no amount and is not multiplied out.
    assert float(summary["total_amount_inr"]) == 1117159
    assert summary["items_without_amount"] == 1


def test_drawing_register_supersedes_old_revisions(world):
    pid = world["project_id"]
    for rev, body in (("R1", b"GA plan level 4 rev R1"), ("R2", b"GA plan level 4 rev R2")):
        r = client.post(
            f"/projects/{pid}/documents",
            headers=world["admin"],
            data={
                "doc_type": "drawing",
                "drawing_number": "A-104",
                "revision": rev,
                "title": "GA plan L4",
            },
            files={"file": (f"A-104-{rev}.txt", body, "text/plain")},
        )
        assert r.status_code == 201, r.text
    current = client.get(f"/projects/{pid}/drawings", headers=world["admin"]).json()
    assert [(d["drawing_number"], d["revision"]) for d in current] == [("A-104", "R2")]
    every = client.get(
        f"/projects/{pid}/drawings", params={"include_superseded": True}, headers=world["admin"]
    ).json()
    assert {d["revision"]: d["status"] for d in every} == {"R1": "superseded", "R2": "current"}


# ------------------------------------------------------ approval and delivery


def test_store_keeper_cannot_approve_but_engineer_can_and_it_is_delivered(world, monkeypatch):
    cid, pid = world["company_id"], world["project_id"]
    r = client.patch(
        f"/projects/{pid}", json={"report_recipients": ["PM@Client.in"]}, headers=world["admin"]
    )
    assert r.json()["report_recipients"] == ["pm@client.in"]

    sent = []
    from app import delivery

    monkeypatch.setattr(
        delivery, "send_email", lambda to, subject, body, pdf: sent.append((to, subject, body))
    )

    r = client.post(f"/projects/{pid}/reports/{DAY.isoformat()}/submit", headers=world["engineer"])
    assert r.status_code == 202, r.text
    pending = client.get("/approvals", params={"project_id": pid}, headers=world["admin"]).json()
    approval = next(a for a in pending if a["item_type"] == "daily_report")

    r = client.post(
        f"/approvals/{approval['id']}/decide", json={"approved": True}, headers=world["store"]
    )
    assert r.status_code == 403
    assert sent == [], "nothing leaves the company without a permitted approver"

    r = client.post(
        f"/approvals/{approval['id']}/decide", json={"approved": True}, headers=world["engineer"]
    )
    assert r.status_code == 200, r.text
    assert len(sent) == 1 and sent[0][0] == ["pm@client.in"]
    assert "Slab pour" in sent[0][2]

    with tenant(cid) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM daily_reports WHERE project_id = %s AND report_date = %s",
            (pid, DAY),
        )
        assert cur.fetchone()["status"] == "sent"
        cur.execute("SELECT status, recipient FROM outbound_messages WHERE project_id = %s", (pid,))
        assert [(r["status"], r["recipient"]) for r in cur.fetchall()] == [("sent", "pm@client.in")]


def test_without_email_an_approved_report_is_not_marked_sent(world):
    """SMTP is not configured in tests: the report stays approved, and the failure is logged."""
    from app.delivery import deliver_daily_report

    cid, pid = world["company_id"], world["project_id"]
    with tenant(cid) as conn, conn.cursor() as cur:
        cur.execute("UPDATE daily_reports SET status = 'approved' WHERE project_id = %s", (pid,))
    status, message = deliver_daily_report(cid, pid, DAY)
    assert status == "approved"
    assert "Not sent" in message


def test_delivery_refuses_a_report_nobody_approved(world):
    from app.delivery import deliver_daily_report

    cid, pid = world["company_id"], world["project_id"]
    with tenant(cid) as conn, conn.cursor() as cur:
        cur.execute("UPDATE daily_reports SET status = 'draft' WHERE project_id = %s", (pid,))
    with pytest.raises(PermissionError):
        deliver_daily_report(cid, pid, DAY)


# ----------------------------------------------------------------- overview


def test_overview_counts_from_stored_rows(world):
    pid = world["project_id"]
    r = client.get(f"/projects/{pid}/overview", headers=world["admin"])
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["boq_items"] == 3
    assert o["current_drawings"] == 1
    assert o["last_reconciliation"]["flagged"] == 1
    assert [f["material"] for f in o["material_flags"]] == ["Cement"]


def test_integrations_are_admin_only_and_never_show_secrets(world):
    assert client.get("/integrations", headers=world["store"]).status_code == 403
    r = client.get("/integrations", headers=world["admin"])
    assert r.status_code == 200
    from app.config import get_settings

    s = get_settings()
    for secret in (s.groq_api_key, s.jwt_secret, s.whatsapp_token, s.whatsapp_app_secret):
        if secret:
            assert secret not in r.text


# ----------------------------------------------------------------- WhatsApp


class FakeGraph:
    def __init__(self):
        self.calls = []

    def invoke(self, state, config):
        self.calls.append(state)
        return {"reply": f"ok: {state['message']}", "route": {"intent": "document_question"}}


def _services(sent, graph=None, transcript="L4 slab 30 cum done"):
    from app.channels.whatsapp_flow import Services

    return Services(
        send=lambda to, text, reply_to=None: sent.append((to, text)),
        download=lambda media_id: (b"OggS-audio", "audio/ogg"),
        transcribe=lambda data, filename, language=None: transcript,
        graph=graph or FakeGraph(),
    )


def _msg(mid, sender, text="", kind="text", media_id=None):
    from app.integrations.whatsapp import Inbound

    return Inbound(
        message_id=mid,
        sender=sender,
        kind=kind,
        text=text,
        media_id=media_id,
        mime_type="audio/ogg" if kind == "voice" else None,
        sent_at=datetime(2026, 12, 9, 6, 30, tzinfo=UTC),
    )


def test_webhook_payload_is_parsed():
    from app.integrations.whatsapp import parse_webhook

    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "contacts": [{"wa_id": "919820022222", "profile": {"name": "Raju"}}],
                            "messages": [
                                {
                                    "id": "wamid.1",
                                    "from": "919820022222",
                                    "timestamp": "1765262000",
                                    "type": "text",
                                    "text": {"body": "cement 20 bags received"},
                                },
                                {
                                    "id": "wamid.2",
                                    "from": "919820022222",
                                    "timestamp": "1765262001",
                                    "type": "audio",
                                    "audio": {"id": "media-9", "mime_type": "audio/ogg"},
                                },
                            ],
                            "statuses": [{"id": "wamid.0", "status": "delivered"}],
                        }
                    }
                ]
            }
        ]
    }
    msgs = parse_webhook(payload)
    assert [(m.kind, m.text, m.media_id) for m in msgs] == [
        ("text", "cement 20 bags received", None),
        ("voice", "", "media-9"),
    ]
    assert msgs[0].sender_name == "Raju"


def test_unknown_numbers_get_one_reply_and_no_data(world):
    from app.channels.whatsapp_flow import UNKNOWN_SENDER, handle_inbound

    sent = []
    graph = FakeGraph()
    handle_inbound(_msg("wamid.u1", "14155550000", "hi"), _services(sent, graph))
    assert sent == [("14155550000", UNKNOWN_SENDER)]
    assert graph.calls == []


def test_a_registered_sender_reaches_the_workflow_once(world):
    from app.channels.whatsapp_flow import handle_inbound

    sent = []
    graph = FakeGraph()
    msg = _msg("wamid.s1", "919820022222", "What is the cover for slabs?")
    handle_inbound(msg, _services(sent, graph))
    handle_inbound(msg, _services(sent, graph))  # WhatsApp redelivery
    assert len(graph.calls) == 1
    state = graph.calls[0]
    # Company and project come from the directory, never from the message.
    assert state["company_id"] == str(world["company_id"])
    assert state["project_id"] == world["project_id"]
    assert state["sender_role"] == "store_keeper"
    assert state["channel"] == "whatsapp" and state["external_id"] == "wamid.s1"
    assert sent == [("919820022222", "ok: What is the cover for slabs?")]


def test_voice_notes_are_transcribed_then_routed(world):
    from app.channels.whatsapp_flow import handle_inbound

    sent = []
    graph = FakeGraph()
    handle_inbound(
        _msg("wamid.v1", "919820022222", kind="voice", media_id="m1"), _services(sent, graph)
    )
    assert graph.calls[0]["message"] == "L4 slab 30 cum done"
    assert graph.calls[0]["kind"] == "voice"
    assert sent[0][1].startswith('Heard: "L4 slab 30 cum done"')


def test_admin_on_several_projects_is_asked_which_one(world):
    from app.channels.whatsapp_flow import handle_inbound

    client.post("/projects", json={"name": "Lakeview A"}, headers=world["admin"])
    sent = []
    graph = FakeGraph()
    handle_inbound(_msg("wamid.a1", "919820011111", "progress?"), _services(sent, graph))
    assert graph.calls == []
    assert "Which project" in sent[-1][1]

    handle_inbound(_msg("wamid.a2", "919820011111", "project 2"), _services(sent, graph))
    assert sent[-1][1] == "Now working on Riverside C."
    handle_inbound(_msg("wamid.a3", "919820011111", "progress?"), _services(sent, graph))
    assert graph.calls[-1]["project_id"] == world["project_id"]


def test_approvals_over_whatsapp_follow_the_same_rules(world):
    """The store keeper sees nothing to approve; the admin approves by number."""
    from app.channels.whatsapp_flow import handle_inbound

    cid, pid = world["company_id"], world["project_id"]
    with tenant(cid) as conn, conn.cursor() as cur:
        cur.execute("UPDATE daily_reports SET status = 'draft' WHERE project_id = %s", (pid,))
        cur.execute("DELETE FROM approvals WHERE project_id = %s", (pid,))
    from app.agents.report_approval import submit_for_approval

    submit_for_approval(cid, _uuid(pid), DAY, draft="report text", project_name="Riverside C")

    sent = []
    handle_inbound(_msg("wamid.p1", "919820022222", "approvals"), _services(sent))
    assert "Nothing is waiting" in sent[-1][1]

    handle_inbound(_msg("wamid.p2", "919820011111", "approvals"), _services(sent))
    assert "1. Daily progress report" in sent[-1][1]
    handle_inbound(_msg("wamid.p3", "919820011111", "reject 1"), _services(sent))
    assert "Say what needs fixing" in sent[-1][1]
    handle_inbound(_msg("wamid.p4", "919820011111", "approve 1"), _services(sent))
    assert sent[-1][1].startswith("Approved: Daily progress report")
