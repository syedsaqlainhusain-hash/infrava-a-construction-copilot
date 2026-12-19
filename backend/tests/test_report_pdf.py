"""The daily report as a PDF: same words as the approved text, and nothing else."""

from __future__ import annotations

import io
import re
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app import delivery
from app.agents.report_approval import submit_for_approval
from app.agents.site_report import SITE_TZ, build_report, handle_site_update, render_report
from app.approvals import decide, list_approvals
from app.auth import create_token, register_user
from app.db.provision import create_company, create_project
from app.db.session import database_ready, tenant
from app.main import app
from app.tools.report_pdf import parse_report, render_pdf

DAY = date(2026, 12, 5)
PASSWORD = "site-office-2026"
TEXT = """Daily progress report - Riverside - 05 Dec 2026
Weather: clear

Work done
  - RCC M25 at Level 7: 18.5 m3
  - Plastering

Against plan
  - RCC M25: 18.5 of 30 m3 (-38.33%)  BEHIND

Labour: 45 total
  - mistri (Raju & Sons): 45

Issues
  - Sand late: truck came at 14:30 (impact: delay)
  - <img src="file:///C:/Windows/win.ini"/> <b>x</b>

Built from 3 site update(s)."""

needs_db = pytest.mark.skipif(not database_ready(), reason="no database reachable")


def _read(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


def _words(text: str) -> str:
    return re.sub(r"\s+", "", text)


# ------------------------------------------------------------------- layout


def test_the_text_is_split_into_its_parts_and_nothing_is_lost():
    r = parse_report(TEXT)
    assert r.title == "Daily progress report - Riverside - 05 Dec 2026"
    assert r.intro == ["Weather: clear"]
    assert [s.heading for s in r.sections] == [
        "Work done",
        "Against plan",
        "Labour: 45 total",
        "Issues",
    ]
    assert r.closing == ["Built from 3 site update(s)."]
    kept = [r.title, *r.intro, *r.closing]
    for s in r.sections:
        kept += [s.heading, *s.items]
    original = [line.removeprefix("  - ").strip() for line in TEXT.splitlines() if line.strip()]
    assert sorted(kept) == sorted(original)


def test_every_figure_in_the_text_is_on_the_page():
    page = _words(_read(render_pdf(TEXT, company="Shreeji", approved_note="Approved by V")))
    for figure in ("18.5m3", "18.5of30m3(-38.33%)", "45total", "14:30", "BEHIND", "ApprovedbyV"):
        assert figure in page
    assert "DRAFT" not in page


def test_markup_in_a_site_message_is_printed_not_obeyed():
    page = _words(_read(render_pdf(TEXT, company="<b>Co</b>", approved_note=None)))
    assert '<imgsrc="file:///C:/Windows/win.ini"/>' in page
    assert "<b>Co</b>" in page


def test_a_draft_says_so_on_every_page():
    long = TEXT.replace("  - Plastering", "\n".join(f"  - Item {i}: {i} m2" for i in range(120)))
    reader = PdfReader(io.BytesIO(render_pdf(long, company="Shreeji", approved_note=None)))
    assert len(reader.pages) > 1
    assert all("DRAFT" in p.extract_text() for p in reader.pages)


# ----------------------------------------------------------------- whose, which


def _pour(cid, pid, activity: str, quantity: float) -> None:
    item = {"activity": activity, "quantity": quantity, "unit": "m3"}
    handle_site_update(
        cid,
        pid,
        text=activity,
        when=datetime(2026, 12, 5, 11, 0, tzinfo=SITE_TZ),
        chat_json_fn=lambda *a, **k: {"work_done": [item]},
        chat_fn=lambda *a, **k: "",
    )


@needs_db
def test_the_pdf_and_email_carry_the_approved_text_only(monkeypatch):
    cid = create_company("Shreeji (pdf)")
    admin = register_user(cid, name="Meera Joshi", email="admin@pdf.in", password=PASSWORD)
    pid = create_project(cid, "Riverside / Tower B")
    outsider = register_user(
        create_company("Rival (pdf)"), name="Rival", email="rival@pdf.in", password=PASSWORD
    )
    client = TestClient(app)
    url = f"/projects/{pid}/reports/{DAY}/pdf"
    headers = {"Authorization": f"Bearer {create_token(admin)}"}
    assert client.get(url, headers=headers).status_code == 404

    _pour(cid, pid, "PCC", 5)
    draft = client.get(url, headers=headers)
    assert draft.headers["content-type"] == "application/pdf"
    assert (
        'filename="DPR-Riverside-Tower-B-2026-12-05-DRAFT.pdf"'
        in (draft.headers["content-disposition"])
    )
    assert "DRAFT" in _read(draft.content)

    emailed = []
    monkeypatch.setattr(delivery, "send_email", lambda to, subject, body, pdf: emailed.append(pdf))
    with tenant(cid) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE projects SET report_recipients = '{pm@client.in}' WHERE id = %s", (pid,)
        )
    text = render_report(build_report(cid, pid, DAY), project_name="Riverside", on_date=DAY)
    submit_for_approval(cid, pid, DAY, draft=text, project_name="Riverside")
    _pour(cid, pid, "Unapproved late entry", 99)
    decide(cid, list_approvals(cid)[0].id, decided_by=admin.user_id, approved=True)

    name, data = emailed[0]
    assert name == "DPR-Riverside-Tower-B-2026-12-05.pdf"
    page = _read(data)
    assert "Approved by Meera Joshi on" in page
    assert "PCC" in page
    assert "late entry" not in page and "DRAFT" not in page
    assert "late entry" not in _read(client.get(url, headers=headers).content)

    theirs = {"Authorization": f"Bearer {create_token(outsider)}"}
    assert client.get(url, headers=theirs).status_code == 404
