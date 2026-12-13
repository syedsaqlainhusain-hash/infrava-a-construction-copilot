"""Submitting a day's report: once per day, and never sent without a person.

The bug these cover: every site update used to pause its own workflow, so four
messages left four identical rows in the queue for the same report.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agents.site_report import handle_site_update, site_date
from app.approvals import decide, list_approvals
from app.auth import register_user
from app.db.provision import create_company, create_project
from app.db.session import database_ready, tenant
from app.main import app

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)

client = TestClient(app)
PASSWORD = "site-office-2026"
EMAIL = "submit@shreeji.in"


def _extractor(payload: dict):
    def fn(role, messages, **kwargs):
        return payload

    return fn


def _no_summary(role, messages, **kwargs):
    return ""


@pytest.fixture(scope="module")
def account():
    """One company and user for the module; the email can only be registered once."""
    company_id = create_company("Shreeji Developers (submit)")
    principal = register_user(company_id, name="Ravi Mehta", email=EMAIL, password=PASSWORD)
    return company_id, principal.user_id


@pytest.fixture
def project(account, request):
    """A fresh project per test, so no test depends on another having run."""
    company_id, user_id = account
    project_id = create_project(company_id, f"Tower D ({request.node.name[:40]})")
    return company_id, project_id, user_id


@pytest.fixture(scope="module")
def headers():
    token = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()[
        "access_token"
    ]
    return {"Authorization": f"Bearer {token}"}


def _send(company_id, project_id, text: str, qty: float):
    return handle_site_update(
        company_id,
        project_id,
        text=text,
        chat_json_fn=_extractor(
            {"work_done": [{"activity": "Excavation", "quantity": qty, "unit": "m3"}]}
        ),
        chat_fn=_no_summary,
    )


def test_recording_updates_queues_nothing(project):
    """Four messages, no approvals: the queue is for reports, not for messages."""
    company_id, project_id, _ = project
    for i, qty in enumerate((10, 20, 30, 40)):
        draft, _ = _send(company_id, project_id, f"excavation lot {i}", qty)
        assert "Excavation" in draft
    assert list_approvals(company_id) == []


def _submit(project_id, headers):
    return client.post(
        f"/projects/{project_id}/reports/{site_date().isoformat()}/submit", headers=headers
    )


def _pending_for(company_id, project_id):
    return [a for a in list_approvals(company_id) if a.project_id == project_id]


def test_submitting_queues_exactly_one_report(project, headers):
    company_id, project_id, _ = project
    _send(company_id, project_id, "excavation more", 15)
    on_date = site_date().isoformat()

    res = client.post(f"/projects/{project_id}/reports/{on_date}/submit", headers=headers)
    assert res.status_code == 202
    assert res.json()["status"] == "awaiting_approval"

    pending = _pending_for(company_id, project_id)
    assert len(pending) == 1
    assert pending[0].item_type == "daily_report"
    assert "Excavation" in pending[0].detail


def test_submitting_twice_does_not_queue_twice(project, headers):
    company_id, project_id, _ = project
    _send(company_id, project_id, "excavation", 12)
    assert _submit(project_id, headers).status_code == 202
    assert _submit(project_id, headers).status_code == 202
    assert len(_pending_for(company_id, project_id)) == 1, "one report, one row in the queue"


def test_approving_marks_the_report_approved_not_sent(project, headers):
    """Approved is not sent: nothing in this system sends anything yet."""
    company_id, project_id, user_id = project
    on_date = site_date()
    _send(company_id, project_id, "excavation", 9)
    _submit(project_id, headers)
    pending = _pending_for(company_id, project_id)
    assert len(pending) == 1

    decide(company_id, pending[0].id, decided_by=user_id, approved=True)

    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM daily_reports WHERE project_id = %s AND report_date = %s",
            (project_id, on_date),
        )
        assert cur.fetchone()["status"] == "approved"
    assert _pending_for(company_id, project_id) == []


def test_an_approved_report_cannot_be_resubmitted(project, headers):
    company_id, project_id, user_id = project
    _send(company_id, project_id, "excavation", 9)
    _submit(project_id, headers)
    pending = _pending_for(company_id, project_id)
    decide(company_id, pending[0].id, decided_by=user_id, approved=True)
    assert _submit(project_id, headers).status_code == 409


def test_a_report_that_does_not_exist_cannot_be_submitted(project, headers):
    _, project_id, _ = project
    res = client.post(f"/projects/{project_id}/reports/2020-01-01/submit", headers=headers)
    assert res.status_code == 404


def test_reading_a_report_rebuilds_it_from_its_updates(project, headers):
    company_id, project_id, _ = project
    for qty in (10, 20, 30, 40, 15):
        _send(company_id, project_id, f"excavation {qty}", qty)
    on_date = site_date().isoformat()
    res = client.get(f"/projects/{project_id}/reports/{on_date}", headers=headers)
    assert res.status_code == 200
    body = res.json()
    # 10 + 20 + 30 + 40 + 15 = 115, across five updates, summed in code.
    total = sum(w["quantity"] for w in body["data"]["work_done"])
    assert total == 115
    assert "Excavation" in body["text"]


def test_another_company_cannot_read_or_submit_the_report(project):
    _, project_id, _ = project
    other = create_company("Rival Constructions (submit)")
    register_user(other, name="Spy", email="rival-submit@rival.in", password=PASSWORD)
    token = client.post(
        "/auth/login", json={"email": "rival-submit@rival.in", "password": PASSWORD}
    ).json()["access_token"]
    rival = {"Authorization": f"Bearer {token}"}
    on_date = site_date().isoformat()

    assert client.get(f"/projects/{project_id}/reports/{on_date}", headers=rival).status_code == 404
    assert (
        client.post(f"/projects/{project_id}/reports/{on_date}/submit", headers=rival).status_code
        == 404
    )
