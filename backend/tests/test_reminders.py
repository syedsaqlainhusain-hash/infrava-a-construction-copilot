"""Reminders: the right person, once, at the right time, and never an action."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agents.report_approval import submit_for_approval
from app.agents.site_report import SITE_TZ, build_report, handle_site_update, render_report
from app.approvals import decide, list_approvals
from app.auth import create_token, link_telegram, register_user, set_phone
from app.channels.conversation import Services, handle_message
from app.db.provision import create_company, create_project
from app.db.session import database_ready, tenant
from app.integrations.message import Inbound
from app.integrations.telegram import TelegramError
from app.main import app
from app.reminders import due_kind, missing_text, send_due
from app.tools.reports import MergedReport, TradeTotal

pytestmark = pytest.mark.skipif(not database_ready(), reason="no database reachable")

PASSWORD = "site-office-2026"
SATURDAY = date(2026, 12, 5)


def at(hour: int, minute: int = 0, day: date = SATURDAY) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=SITE_TZ)


class Outbox:
    def __init__(self, error: TelegramError | None = None):
        self.sent: list[tuple[str, str, list | None]] = []
        self.error = error

    def __call__(self, chat, text, *, options=None, **kw):
        if self.error:
            raise self.error
        self.sent.append((chat, text, options))

    @property
    def chats(self) -> list[str]:
        return [s[0] for s in self.sent]


_phones = iter(range(9840000001, 9840009999))
_chats = iter(range(7001, 7999))


def _person(cid, pid, name: str, role: str | None, **kw) -> SimpleNamespace:
    phone, chat = str(next(_phones)), next(_chats)
    user = register_user(
        cid, name=name, email=f"{chat}@rem.in", password=PASSWORD, phone=phone, **kw
    )
    if role:
        with tenant(cid) as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO project_members (project_id, user_id, role) VALUES (%s, %s, %s)",
                (pid, user.user_id, role),
            )
    assert link_telegram(chat, f"91{phone}")
    return SimpleNamespace(id=user.user_id, chat=str(chat), principal=user)


@pytest.fixture
def site():
    """A fresh company per test; everyone from earlier tests is unlinked first."""
    from app.db.session import connection

    with connection() as conn:
        conn.execute("DELETE FROM telegram_links")
    cid = create_company("Shreeji (reminders)")
    pid = create_project(cid, "Riverside R")
    admin = _person(cid, pid, "Admin", None, is_admin=True)
    return SimpleNamespace(
        cid=cid,
        pid=pid,
        admin=admin,
        engineer=_person(cid, pid, "Vikram", "site_engineer"),
        manager=_person(cid, pid, "Meera", "project_manager"),
        keeper=_person(cid, pid, "Raju", "store_keeper"),
    )


def _update(site, when: datetime, **extraction) -> None:
    data = extraction or {"work_done": [{"activity": "PCC", "quantity": 5, "unit": "m3"}]}
    handle_site_update(
        site.cid,
        site.pid,
        text="update",
        when=when,
        chat_json_fn=lambda *a, **k: data,
        chat_fn=lambda *a, **k: "",
    )


def _submit(site) -> None:
    text = render_report(
        build_report(site.cid, site.pid, SATURDAY), project_name="Riverside R", on_date=SATURDAY
    )
    submit_for_approval(site.cid, site.pid, SATURDAY, draft=text, project_name="Riverside R")


# -------------------------------------------------------------------- when


@pytest.mark.parametrize(
    ("hour", "minute", "kind"),
    [
        (17, 29, None),
        (17, 30, "missing_info"),
        (20, 59, "missing_info"),
        (21, 0, "not_approved"),
        (22, 59, "not_approved"),
        (23, 0, None),
        (0, 5, None),
    ],
)
def test_each_reminder_has_its_hours(hour, minute, kind):
    assert due_kind(at(hour, minute)) == kind


def test_the_clock_is_the_sites_not_the_servers():
    from datetime import UTC

    assert due_kind(datetime(2026, 12, 5, 12, 0, tzinfo=UTC)) == "missing_info"  # 17:30 IST


# -------------------------------------------------------------------- what


def test_only_what_is_missing_is_asked_for():
    labour = [TradeTotal(trade="mistri", count=4)]
    full = MergedReport(update_count=1, weather="clear", manpower=labour)
    assert missing_text(full, "P", SATURDAY) is None
    no_weather = full.model_copy(update={"weather": ""})
    assert "has no weather yet" in missing_text(no_weather, "P", SATURDAY)
    neither = no_weather.model_copy(update={"manpower": []})
    assert "has no labour count and no weather yet" in missing_text(neither, "P", SATURDAY)


def test_an_empty_sunday_is_left_alone():
    assert missing_text(MergedReport(), "P", date(2026, 12, 6)) is None
    assert "no site update yet" in missing_text(MergedReport(), "P", SATURDAY)


# --------------------------------------------------------------- who, how often


def test_the_engineer_is_asked_once_for_missing_labour(site):
    _update(site, at(11))
    out = Outbox()
    assert send_due(out, at(17, 0)) == 0
    assert send_due(out, at(17, 31)) == 1
    assert send_due(out, at(17, 32)) == 0
    assert out.chats == [site.engineer.chat]
    assert "no labour count and no weather" in out.sent[0][1]


def test_a_project_nobody_uses_is_never_chased(site):
    out = Outbox()
    assert send_due(out, at(18)) == 0
    _update(site, at(11, day=date(2026, 11, 20)))  # over a week ago
    assert send_due(out, at(18)) == 0


def test_approvers_get_the_text_and_buttons_and_nothing_is_decided(site):
    _update(site, at(11))
    _submit(site)
    out = Outbox()
    assert send_due(out, at(18)) == 0, "a submitted report is not the engineer's to fill"
    assert send_due(out, at(21)) == 2
    assert sorted(out.chats) == sorted([site.engineer.chat, site.manager.chat])
    _, text, options = out.sent[0]
    pending = list_approvals(site.cid)
    assert "PCC: 5 m3" in text
    assert options[0][0] == ("Approve", f"approve:{pending[0].id}")
    assert len(pending) == 1, "a reminder must never approve anything (rule 3)"


def test_a_draft_nobody_submitted_is_mentioned_and_an_approved_one_is_not(site):
    _update(site, at(11))
    out = Outbox()
    assert send_due(out, at(21)) == 2
    assert "still a draft" in out.sent[0][1]

    with tenant(site.cid) as conn:
        conn.execute("DELETE FROM reminders_sent")
    _submit(site)
    decide(site.cid, list_approvals(site.cid)[0].id, decided_by=site.admin.id, approved=True)
    assert send_due(Outbox(), at(21, 5)) == 0


def test_admins_are_told_when_no_engineer_can_be_reached(site):
    _update(site, at(11))
    set_phone(site.cid, site.engineer.id, None)  # ends their Telegram access too
    out = Outbox()
    send_due(out, at(18))
    assert out.chats == [site.admin.chat]


def test_a_network_failure_is_retried_but_a_block_is_not(site):
    _update(site, at(11))
    assert send_due(Outbox(TelegramError("timed out")), at(18)) == 0
    assert send_due(Outbox(TelegramError("bot was blocked", 403)), at(18, 1)) == 0
    assert send_due(Outbox(), at(18, 2)) == 0, "blocked: not tried again today"

    with tenant(site.cid) as conn:
        conn.execute("DELETE FROM reminders_sent")
    assert send_due(Outbox(TelegramError("timed out")), at(18, 3)) == 0
    assert send_due(Outbox(), at(18, 4)) == 1


# --------------------------------------------------------------- switching off


def _say(site, person, text: str, files: list | None = None) -> str:
    replies = []
    services = Services(
        send=lambda to, body, **kw: replies.append(body),
        download=None,
        transcribe=None,
        channel="telegram",
        send_document=(lambda *a: files.append(a)) if files is not None else None,
    )
    msg = Inbound(
        f"rem:{person.chat}:{next(_chats)}", person.chat, "text", text, None, None, at(12)
    )
    handle_message(msg, site.cid, person.id, services)
    return replies[-1] if replies else ""


def test_a_person_can_switch_their_own_reminders_off(site):
    _update(site, at(11))
    assert "Reminders are on" in _say(site, site.manager, "reminders")
    assert "Reminders are off" in _say(site, site.manager, "Reminders off")
    out = Outbox()
    send_due(out, at(21))
    assert out.chats == [site.engineer.chat]


def test_a_project_can_be_switched_off_by_its_manager_only(site):
    _update(site, at(11))
    client = TestClient(app)

    def patch(person):
        token = {"Authorization": f"Bearer {create_token(person.principal)}"}
        return client.patch(f"/projects/{site.pid}", json={"reminders": False}, headers=token)

    assert patch(site.keeper).status_code == 403
    assert patch(site.manager).json()["reminders"] is False
    assert send_due(Outbox(), at(18)) == 0


def test_the_pdf_can_be_asked_for_in_the_chat(site):
    files: list = []
    assert "no daily report" in _say(site, site.engineer, "pdf", files)
    _update(site, at(11))
    _say(site, site.engineer, "pdf", files)
    chat, name, data = files[0]
    assert chat == site.engineer.chat
    assert name == "DPR-Riverside-R-2026-12-05-DRAFT.pdf"
    assert data.startswith(b"%PDF")
    assert "web app" in _say(site, site.engineer, "pdf")  # an app that cannot send files
