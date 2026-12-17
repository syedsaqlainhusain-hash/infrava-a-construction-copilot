"""The approval queue: agents draft, people send (rule 3).

The important cases here are the ones about what must *not* happen -- nothing
proceeds unapproved, nothing times out into being sent, and no company can
decide another's approvals.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.agents.graph import close_checkpointer, get_shared_graph
from app.agents.report_approval import submit_for_approval, submit_graph, thread_for
from app.agents.site_report import SITE_TZ, build_report, handle_site_update, render_report
from app.approvals import ApprovalError, decide, list_approvals
from app.auth import register_user
from app.db.provision import create_company, create_project
from app.db.session import database_ready, tenant
from app.main import app

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)

client = TestClient(app)
PASSWORD = "site-office-2026"


def _extract_slab(role, messages, **kwargs):
    """What the extractor returns for the slab message. No network in these tests."""
    return {
        "work_done": [{"activity": "RCC slab", "location": "L7", "quantity": 142, "unit": "m3"}],
        "manpower": [],
        "materials": [],
        "equipment": [],
        "issues": [],
        "weather": "",
        "missing_info": [],
    }


def _no_summary(role, messages, **kwargs):
    """The report summary is prose; these tests are about the gate, not the prose."""
    return ""


@pytest.fixture(scope="module")
def company():
    company_id = create_company("Shreeji Developers (approvals)")
    project_id = create_project(company_id, "Riverside Tower B")
    register_user(company_id, name="Ananya Rao", email="approve@shreeji.in", password=PASSWORD)
    return company_id, project_id


def _headers(email: str) -> dict[str, str]:
    token = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()[
        "access_token"
    ]
    return {"Authorization": f"Bearer {token}"}


def _start_pending(company, day: int) -> str:
    """Record a site update, submit that day's report, and return the approval.

    Each test takes its own date, because a report is submitted once per
    project per day -- that is the point of the change these cover.
    """
    company_id, project_id = company
    on_date = date(2026, 12, day)

    handle_site_update(
        company_id,
        project_id,
        text="L7 slab cast ho gaya, 142 cube",
        project_name="Riverside Tower B",
        when=datetime(2026, 12, day, 10, 0, tzinfo=SITE_TZ),
        chat_json_fn=_extract_slab,
        chat_fn=_no_summary,
    )
    report = build_report(company_id, project_id, on_date)
    submit_for_approval(
        company_id,
        project_id,
        on_date,
        draft=render_report(report, project_name="Riverside Tower B", on_date=on_date),
    )

    thread_id = thread_for(project_id, on_date)
    pending = [a for a in list_approvals(company_id) if a.thread_id == thread_id]
    assert len(pending) == 1, "the pause must be recorded exactly once"
    return str(pending[0].id)


def test_a_report_pauses_and_is_not_sent(company):
    company_id, _ = company
    approval_id = _start_pending(company, 1)
    waiting = [a for a in list_approvals(company_id) if str(a.id) == approval_id]
    assert waiting[0].status == "pending"
    assert waiting[0].item_type == "daily_report"
    # The draft on the row is the real report, not an echo of the message:
    # it carries the extracted quantity and says what it was built from.
    assert "142 m3" in waiting[0].detail
    assert "RCC slab" in waiting[0].detail
    assert "Built from 1 site update(s)." in waiting[0].detail


def test_nothing_approves_itself(company):
    """No timeout, no default: an unanswered request simply stays pending."""
    company_id, project_id = company
    approval_id = _start_pending(company, 2)
    # Re-running the same thread must not nudge it along.
    submit_graph().invoke(
        None,
        config={"configurable": {"thread_id": thread_for(project_id, date(2026, 12, 2))}},
    )
    still = [a for a in list_approvals(company_id) if str(a.id) == approval_id]
    assert still and still[0].status == "pending"


def test_approving_records_who_decided(company):
    company_id, _ = company
    approval_id = _start_pending(company, 3)
    headers = _headers("approve@shreeji.in")
    resp = client.post(f"/approvals/{approval_id}/decide", headers=headers, json={"approved": True})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"
    assert resp.json()["decided_by"]
    # It leaves the pending queue.
    assert all(str(a.id) != approval_id for a in list_approvals(company_id))


def test_sending_back_keeps_the_reason(company):
    approval_id = _start_pending(company, 4)
    headers = _headers("approve@shreeji.in")
    resp = client.post(
        f"/approvals/{approval_id}/decide",
        headers=headers,
        json={"approved": False, "comment": "Brickwork is 28 cube, not 24."},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "rejected"
    assert "28 cube" in resp.json()["comment"]


def test_deciding_twice_is_refused(company):
    approval_id = _start_pending(company, 5)
    headers = _headers("approve@shreeji.in")
    assert (
        client.post(
            f"/approvals/{approval_id}/decide", headers=headers, json={"approved": True}
        ).status_code
        == 200
    )
    second = client.post(
        f"/approvals/{approval_id}/decide", headers=headers, json={"approved": False}
    )
    assert second.status_code == 409


def test_a_decision_is_written_to_the_audit_log(company):
    company_id, _ = company
    approval_id = _start_pending(company, 6)
    headers = _headers("approve@shreeji.in")
    client.post(f"/approvals/{approval_id}/decide", headers=headers, json={"approved": True})
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT action, actor FROM audit_log WHERE item_id = %s", (approval_id,))
        rows = cur.fetchall()
    assert rows and rows[0]["action"] == "approval.approved"
    assert rows[0]["actor"].startswith("user:")


def test_another_company_can_neither_see_nor_decide_it(company):
    approval_id = _start_pending(company, 7)
    outsider_id = create_company("Rival Infra (approvals)")
    register_user(outsider_id, name="Rival", email="rival-approvals@rival.in", password=PASSWORD)
    outsider = _headers("rival-approvals@rival.in")

    assert client.get("/approvals", headers=outsider).json() == []
    # Not 403: the response must not confirm the id exists elsewhere.
    assert client.get(f"/approvals/{approval_id}", headers=outsider).status_code == 404
    assert (
        client.post(
            f"/approvals/{approval_id}/decide", headers=outsider, json={"approved": True}
        ).status_code
        == 404
    )
    # And it is still pending, untouched.
    company_id, _ = company
    assert any(str(a.id) == approval_id for a in list_approvals(company_id))


def test_the_queue_needs_a_token():
    assert client.get("/approvals").status_code == 401


def test_a_pause_survives_a_restart(company):
    """The reason checkpoints had to move to Postgres.

    Dropping the checkpointer and rebuilding the graph is what a redeploy does
    to a running process. The paused workflow must still be there afterwards.
    """
    company_id, _ = company
    approval_id = _start_pending(company, 8)

    close_checkpointer()  # as if the process had exited
    # Rebuild the graph the report is paused on, the way a redeploy would.
    # close_checkpointer() dropped it, so this compiles a fresh one.
    from app.agents.report_approval import submit_graph

    rebuilt = submit_graph()

    still_pending = [a for a in list_approvals(company_id) if str(a.id) == approval_id]
    assert still_pending, "the approval must outlive the process"

    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM users LIMIT 1")
        user_id = cur.fetchone()["id"]

    decided = decide(
        company_id,
        still_pending[0].id,
        decided_by=user_id,
        approved=True,
        graph=rebuilt,
    )
    assert decided.status == "approved"


def test_deciding_something_that_does_not_exist(company):
    import uuid

    company_id, _ = company
    with pytest.raises(ApprovalError):
        decide(company_id, uuid.uuid4(), decided_by=uuid.uuid4(), approved=True)


def test_a_material_entry_is_recorded_not_dropped(company):
    """A store keeper's challan used to reach a stub and vanish.

    material_entry now routes to the site report agent, which stores the
    message and writes the movement. Nothing about it needs approving.
    """
    company_id, project_id = company

    def route_material(role, messages, **kwargs):
        if role == "extractor":
            return {
                "materials": [
                    {
                        "material": "Reinforcement steel",
                        "movement": "received",
                        "quantity": 2.5,
                        "unit": "MT",
                        "challan_no": "CH-9001",
                    }
                ]
            }
        return {
            "intent": "material_entry",
            "language": "en",
            "summary_en": "2.5 MT steel received",
            "confidence": 0.95,
        }

    get_shared_graph().invoke(
        {
            "message": "2.5 MT sariya aaya, challan CH-9001",
            "sender_role": "store_keeper",
            "company_id": str(company_id),
            "project_id": str(project_id),
        },
        config={
            "configurable": {
                "thread_id": "material-entry-1",
                "chat_json": route_material,
                "chat": _no_summary,
            }
        },
    )

    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT quantity, challan_no FROM material_movements"
            " WHERE project_id = %s AND material = 'Reinforcement steel'",
            (project_id,),
        )
        rows = cur.fetchall()
    assert len(rows) == 1, "the delivery must be recorded, not answered and dropped"
    assert float(rows[0]["quantity"]) == 2.5
    assert rows[0]["challan_no"] == "CH-9001"


def test_a_material_question_is_answered_by_reconciliation(company):
    """Answered from recorded data, with no model call after routing."""
    company_id, project_id = company
    calls = []

    def route_query(role, messages, **kwargs):
        calls.append(role)
        return {
            "intent": "material_query",
            "language": "en",
            "summary_en": "cement variance?",
            "confidence": 0.95,
        }

    out = get_shared_graph().invoke(
        {
            "message": "cement ka variance kya hai is month?",
            "sender_role": "project_manager",
            "company_id": str(company_id),
            "project_id": str(project_id),
        },
        config={"configurable": {"thread_id": "material-query-1", "chat_json": route_query}},
    )
    assert out["reply"].startswith("Material reconciliation")
    assert calls == ["router"], "reconciliation numbers come from code, not the model"
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM reconciliation_runs WHERE project_id = %s", (project_id,)
        )
        assert cur.fetchone()["n"] >= 1, "every run is stored so its figures can be traced"
