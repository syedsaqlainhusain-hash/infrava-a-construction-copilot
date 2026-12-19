"""Telegram, end to end against the database. Nothing here reaches Telegram.

The Bot API is replaced by a recorder behind httpx's MockTransport, so the
real client code runs: URLs, payloads, splitting, buttons and redaction.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import delivery
from app.agents.report_approval import submit_for_approval
from app.agents.site_report import SITE_TZ, build_report, handle_site_update, render_report
from app.approvals import decide, list_approvals
from app.auth import (
    authenticate,
    create_token,
    lookup_phone,
    lookup_telegram,
    register_user,
    set_phone,
)
from app.channels.telegram_flow import (
    ASK_NUMBER,
    EDITED,
    NOT_REGISTERED,
    NOT_YOURS,
    TYPED_NUMBER,
    handle_update,
    telegram_services,
)
from app.db.provision import create_company, create_project
from app.db.session import database_ready, tenant
from app.integrations.telegram import TelegramClient, TelegramError, parse_message
from app.main import app

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)

TOKEN = "123456:TEST-token_value"
PASSWORD = "site-office-2026"
DAY = date(2026, 12, 5)
NOON = int(datetime(2026, 12, 5, 12, 0, tzinfo=SITE_TZ).timestamp())
ENGINEER, KEEPER, STRANGER = 5001, 5002, 5999


class FakeTelegram:
    """Records calls to the Bot API and answers like it."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.client = TelegramClient(
            TOKEN, http=httpx.Client(transport=httpx.MockTransport(self._answer))
        )

    def _answer(self, request: httpx.Request) -> httpx.Response:
        if "/file/bot" in request.url.path:
            return httpx.Response(200, content=b"OggS-audio")
        method = request.url.path.rsplit("/", 1)[-1]
        self.calls.append((method, json.loads(request.content or b"{}")))
        result = {"file_path": "voice/file_1.oga"} if method == "getFile" else {}
        return httpx.Response(200, json={"ok": True, "result": result})

    @property
    def sent(self) -> list[dict]:
        return [body for method, body in self.calls if method == "sendMessage"]


class FakeGraph:
    def __init__(self):
        self.states: list[dict] = []

    def invoke(self, state, config):
        self.states.append(state)
        return {"reply": f"ok: {state['message']}", "route": {"intent": "document_question"}}


_next_id = iter(range(1, 10_000))


def _message(sender: int, *, chat_type: str = "private", **content) -> dict:
    return {
        "message_id": next(_next_id),
        "date": NOON,
        "chat": {"id": sender, "type": chat_type},
        "from": {"id": sender, "is_bot": False, "first_name": "Test"},
        **content,
    }


def _press(sender: int, data: str) -> dict:
    return {
        "callback_query": {
            "id": "cb",
            "from": {"id": sender},
            "data": data,
            "message": {"message_id": 77, "chat": {"id": sender, "type": "private"}},
        }
    }


@pytest.fixture(scope="module")
def site():
    """An engineer and a store keeper on one project, both linked to Telegram."""
    cid = create_company("Shreeji Developers (telegram)")
    register_user(cid, name="Admin", email="admin@tg.in", password=PASSWORD)
    engineer = register_user(
        cid, name="Vikram", email="se@tg.in", password=PASSWORD, phone="9830011111"
    )
    keeper = register_user(
        cid, name="Raju", email="store@tg.in", password=PASSWORD, phone="9830022222"
    )
    pid = create_project(cid, "Riverside T")
    with tenant(cid) as conn, conn.cursor() as cur:
        for user, role in ((engineer, "site_engineer"), (keeper, "store_keeper")):
            cur.execute(
                "INSERT INTO project_members (project_id, user_id, role) VALUES (%s, %s, %s)",
                (pid, user.user_id, role),
            )
    tg = FakeTelegram()
    for account, phone in ((ENGINEER, "+919830011111"), (KEEPER, "919830022222")):
        handle_update(
            {"message": _message(account, contact={"user_id": account, "phone_number": phone})},
            tg.client,
        )
    assert [m["text"].split("\n")[0] for m in tg.sent] == [
        "Connected. Hello Vikram.",
        "Connected. Hello Raju.",
    ]
    return SimpleNamespace(cid=cid, pid=pid, engineer=engineer.user_id, keeper=keeper.user_id)


@pytest.fixture
def tg():
    return FakeTelegram()


# ----------------------------------------------------------------- linking


def test_a_stranger_is_asked_for_their_number_and_shown_nothing(site, tg):
    handle_update({"message": _message(STRANGER, text="cement stock?")}, tg.client)
    assert [m["text"] for m in tg.sent] == [ASK_NUMBER]
    assert tg.sent[0]["reply_markup"]["keyboard"][0][0]["request_contact"] is True


def test_a_typed_number_is_told_to_use_the_button_and_does_not_link(site, tg):
    handle_update({"message": _message(STRANGER, text="+91 98765 43210")}, tg.client)
    assert [m["text"] for m in tg.sent] == [TYPED_NUMBER]
    assert lookup_telegram(STRANGER) is None


def test_someone_elses_contact_card_does_not_link(site, tg):
    """Forwarding the engineer's contact must not give you the engineer's access."""
    card = {"user_id": ENGINEER, "phone_number": "919830011111"}
    handle_update({"message": _message(STRANGER, contact=card)}, tg.client)
    handle_update(
        {"message": _message(STRANGER, contact={"phone_number": "919830011111"})}, tg.client
    )
    assert [m["text"] for m in tg.sent] == [NOT_YOURS, NOT_YOURS]
    assert lookup_telegram(STRANGER) is None


def test_a_number_on_no_profile_does_not_link(site, tg):
    card = {"user_id": STRANGER, "phone_number": "919999900000"}
    handle_update({"message": _message(STRANGER, contact=card)}, tg.client)
    assert tg.sent[0]["text"] == NOT_REGISTERED


def test_a_foreign_number_is_not_mistaken_for_an_indian_one(site):
    """+65 9123 4567 is ten digits. It is not 91 65912 34567."""
    other = create_company("Foreign number check")
    register_user(
        other, name="Asha", email="asha@tg.in", password=PASSWORD, phone="+91 65912 34567"
    )
    assert lookup_phone("916591234567") is not None
    assert lookup_phone("6591234567") is None


def test_removing_the_phone_ends_telegram_access(site, tg):
    cid = create_company("Leaver check")
    user = register_user(
        cid, name="Leaver", email="leaver@tg.in", password=PASSWORD, phone="9830033333"
    )
    card = {"user_id": 5003, "phone_number": "919830033333"}
    handle_update({"message": _message(5003, contact=card)}, tg.client)
    assert lookup_telegram(5003) == (cid, user.user_id)
    set_phone(cid, user.user_id, None)
    assert lookup_telegram(5003) is None


def test_groups_are_ignored(site, tg):
    handle_update({"message": _message(ENGINEER, chat_type="group", text="stock?")}, tg.client)
    assert tg.calls == []


# ------------------------------------------------------------ conversation


def _services(tg, graph, transcript="L4 slab 30 cum"):
    services = telegram_services(tg.client)
    services.graph = graph
    services.transcribe = lambda data, filename: transcript
    return services


def test_a_message_reaches_the_workflow_once_for_the_right_company(site, tg):
    graph = FakeGraph()
    update = {"message": _message(KEEPER, text="cover for slabs?")}
    handle_update(update, tg.client, _services(tg, graph))
    handle_update(update, tg.client, _services(tg, graph))  # redelivered
    assert len(graph.states) == 1
    state = graph.states[0]
    assert (state["company_id"], state["project_id"]) == (str(site.cid), str(site.pid))
    assert (state["channel"], state["sender_role"]) == ("telegram", "store_keeper")
    assert [m["text"] for m in tg.sent] == ["ok: cover for slabs?"]


def test_voice_notes_are_transcribed(site, tg):
    graph = FakeGraph()
    voice = {"file_id": "f1", "mime_type": "audio/ogg"}
    handle_update({"message": _message(ENGINEER, voice=voice)}, tg.client, _services(tg, graph))
    assert graph.states[0]["message"] == "L4 slab 30 cum"
    assert graph.states[0]["kind"] == "voice"
    assert tg.sent[0]["text"].startswith('Heard: "L4 slab 30 cum"')


def test_a_photo_is_kept_on_the_site_record(site, tg):
    photo = [{"file_id": "small"}, {"file_id": "large"}]
    handle_update({"message": _message(ENGINEER, photo=photo)}, tg.client)
    assert ("getFile", {"file_id": "large"}) in tg.calls
    with tenant(site.cid) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT kind, file_url FROM site_updates WHERE project_id = %s AND channel = 'telegram'",
            (site.pid,),
        )
        row = cur.fetchone()
    assert row["kind"] == "photo"
    assert row["file_url"].endswith(".jpg")


def test_a_photo_is_listed_with_the_day_and_only_colleagues_can_open_it(site, tg):
    photo = [{"file_id": "large"}]
    handle_update({"message": _message(ENGINEER, photo=photo)}, tg.client)
    client = TestClient(app)

    def headers(principal):
        return {"Authorization": f"Bearer {create_token(principal)}"}

    mine = headers(authenticate("se@tg.in", PASSWORD))
    day = client.get(f"/projects/{site.pid}/reports/{DAY}/updates", headers=mine).json()
    sent = [u for u in day if u["kind"] == "photo"][-1]
    assert sent["sender"] == "Vikram"

    url = f"/projects/{site.pid}/updates/{sent['id']}/file"
    got = client.get(url, headers=mine)
    assert got.status_code == 200
    assert got.headers["content-type"] == "image/jpeg"
    assert got.content == b"OggS-audio"  # whatever the fake Telegram served
    assert client.get(url).status_code == 401

    rival = register_user(
        create_company("Rival (photos)"), name="Rival", email="rival@tg.in", password=PASSWORD
    )
    assert client.get(url, headers=headers(rival)).status_code == 404

    # A path that points outside the store is never followed.
    with tenant(site.cid) as conn:
        conn.execute(
            "UPDATE site_updates SET file_url = '../../pyproject.toml' WHERE id = %s", (sent["id"],)
        )
    assert client.get(url, headers=mine).status_code == 404


def test_an_edit_is_not_silently_ignored(site, tg):
    handle_update({"edited_message": _message(ENGINEER, text="28 bags")}, tg.client)
    assert [m["text"] for m in tg.sent] == [EDITED]


def test_slash_commands_and_project_buttons(site, tg):
    handle_update({"message": _message(KEEPER, text="/start")}, tg.client)
    assert tg.sent[-1]["text"].startswith("What you can do here")
    handle_update({"message": _message(KEEPER, text="/project@Infravabot")}, tg.client)
    button = tg.sent[-1]["reply_markup"]["inline_keyboard"][0][0]
    assert button == {"text": "Riverside T", "callback_data": f"project:{site.pid}"}
    handle_update(_press(KEEPER, button["callback_data"]), tg.client)
    assert tg.sent[-1]["text"] == "Now working on Riverside T."


def test_a_button_for_another_companys_project_does_nothing(site, tg):
    other = create_company("Rival Infra (telegram)")
    rival_project = create_project(other, "Secret Tower")
    handle_update(_press(KEEPER, f"project:{rival_project}"), tg.client)
    assert tg.sent[-1]["text"] == "You are no longer on that project."


# --------------------------------------------------------------- approvals


def _pour(site, activity: str, quantity: float, hour: int) -> None:
    item = {"activity": activity, "quantity": quantity, "unit": "m3"}
    handle_site_update(
        site.cid,
        site.pid,
        text=activity,
        when=datetime(2026, 12, 5, hour, 0, tzinfo=SITE_TZ),
        chat_json_fn=lambda *a, **k: {"work_done": [item]},
        chat_fn=lambda *a, **k: "",
    )


def _submit(site) -> None:
    draft = render_report(
        build_report(site.cid, site.pid, DAY), project_name="Riverside T", on_date=DAY
    )
    submit_for_approval(site.cid, site.pid, DAY, draft=draft, project_name="Riverside T")


def test_send_back_correct_resubmit_approve(site, tg, monkeypatch):
    """The whole loop, by button. What is emailed is exactly what was approved."""
    emailed = []
    monkeypatch.setattr(delivery, "send_email", lambda to, subject, body, pdf: emailed.append(body))
    with tenant(site.cid) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE projects SET report_recipients = '{pm@client.in}' WHERE id = %s", (site.pid,)
        )
    _pour(site, "PCC", 5, 10)
    _submit(site)

    # The approver sees the report itself above the buttons, not only a title.
    handle_update({"message": _message(ENGINEER, text="/approvals")}, tg.client)
    shown = tg.sent[-1]
    assert "PCC: 5 m3" in shown["text"]
    approve, send_back = shown["reply_markup"]["inline_keyboard"][0]

    # A store keeper pressing the same button is refused.
    handle_update(_press(KEEPER, approve["callback_data"]), tg.client)
    assert tg.sent[-1]["text"] == "You are not allowed to decide this."

    # Send back asks for a reason, and the reply to that question decides it.
    handle_update(_press(ENGINEER, send_back["callback_data"]), tg.client)
    question = tg.sent[-1]
    assert question["reply_markup"] == {"force_reply": True}
    assert len(list_approvals(site.cid)) == 1, "nothing is decided until a reason is given"
    asked = {"text": question["text"], "from": {"is_bot": True}}
    handle_update(
        {"message": _message(ENGINEER, text="PCC was 6", reply_to_message=asked)}, tg.client
    )
    assert tg.sent[-1]["text"].startswith("Sent back: Daily progress report")
    assert list_approvals(site.cid, status="rejected")[0].comment == "PCC was 6"

    # Corrected and submitted again: it is back in the queue.
    _pour(site, "Shuttering", 12, 15)
    _submit(site)
    _submit(site)
    pending = list_approvals(site.cid)
    assert len(pending) == 1
    assert "Shuttering" in pending[0].detail

    # An entry that arrives after submission is not in what gets emailed.
    _pour(site, "Late entry", 99, 18)
    handle_update(_press(ENGINEER, f"approve:{pending[0].id}"), tg.client)
    assert tg.sent[-1]["text"].startswith("Approved: Daily progress report")
    assert emailed == [pending[0].detail]
    assert "Late entry" not in emailed[0]

    # Pressing an old button again changes nothing.
    handle_update(_press(ENGINEER, f"approve:{pending[0].id}"), tg.client)
    assert tg.sent[-1]["text"] == "This was already approved."
    assert len(emailed) == 1


def test_a_second_rejection_can_also_be_resubmitted(site):
    pid = create_project(site.cid, "Twice rejected")
    for round_no in (1, 2, 3):
        submit_for_approval(site.cid, pid, DAY, draft=f"draft {round_no}")
        pending = [a for a in list_approvals(site.cid) if a.project_id == pid]
        assert [a.detail for a in pending] == [f"draft {round_no}"]
        decide(site.cid, pending[0].id, decided_by=site.engineer, approved=False, comment="again")


# ------------------------------------------------------------------ client


def test_long_replies_are_split_with_buttons_on_the_last_part(tg):
    tg.client.send("1", "line of text\n" * 700, options=[[("Approve", "approve:x")]])
    assert len(tg.sent) == 3  # 9,100 characters at 4,096 each
    assert all(len(m["text"]) <= 4096 for m in tg.sent)
    assert ["reply_markup" in m for m in tg.sent] == [False, False, True]


def test_the_token_never_reaches_a_log_or_an_error(caplog):
    def refuse(request):
        raise httpx.ConnectError(f"cannot reach {request.url}")

    client = TelegramClient(TOKEN, http=httpx.Client(transport=httpx.MockTransport(refuse)))
    with pytest.raises(TelegramError) as failed:
        client.call("getMe")
    assert TOKEN not in str(failed.value)

    with caplog.at_level(logging.INFO, logger="httpx"):
        FakeTelegram().client.call("getMe")
    assert "bot<token>" in caplog.text
    assert TOKEN not in caplog.text


def test_unsupported_content_is_recognised():
    assert parse_message(_message(1, sticker={"file_id": "s"})).kind == "other"
    assert parse_message(_message(1, photo=[{"file_id": "p"}], caption="challan")).text == "challan"
