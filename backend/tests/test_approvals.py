"""The approval queue: agents draft, people send (rule 3).

The important cases here are the ones about what must *not* happen -- nothing
proceeds unapproved, nothing times out into being sent, and no company can
decide another's approvals.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agents.graph import build_graph, close_checkpointer, get_shared_graph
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


def _route_to_site_update(role, messages, **kwargs):
    return {
        "intent": "site_update",
        "language": "en",
        "summary_en": "L7 slab cast, 142 cube",
        "confidence": 0.95,
    }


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


def _start_pending(company, thread_id: str) -> str:
    """Run a workflow that pauses for approval. Returns the approval id."""
    company_id, project_id = company
    get_shared_graph().invoke(
        {
            "message": "L7 slab cast ho gaya, 142 cube",
            "sender_role": "site_engineer",
            "company_id": str(company_id),
            "project_id": str(project_id),
        },
        config={"configurable": {"thread_id": thread_id, "chat_json": _route_to_site_update}},
    )
    pending = [a for a in list_approvals(company_id) if a.thread_id == thread_id]
    assert len(pending) == 1, "the pause must be recorded exactly once"
    return str(pending[0].id)


def test_a_report_pauses_and_is_not_sent(company):
    company_id, _ = company
    approval_id = _start_pending(company, "appr-pause")
    waiting = [a for a in list_approvals(company_id) if str(a.id) == approval_id]
    assert waiting[0].status == "pending"
    assert waiting[0].item_type == "daily_report"
    # The draft is on the row, so the queue can show what is being decided.
    assert "142 cube" in waiting[0].detail


def test_nothing_approves_itself(company):
    """No timeout, no default: an unanswered request simply stays pending."""
    company_id, _ = company
    approval_id = _start_pending(company, "appr-timeout")
    # Re-running the same thread must not nudge it along.
    get_shared_graph().invoke(None, config={"configurable": {"thread_id": "appr-timeout"}})
    still = [a for a in list_approvals(company_id) if str(a.id) == approval_id]
    assert still and still[0].status == "pending"


def test_approving_records_who_decided(company):
    company_id, _ = company
    approval_id = _start_pending(company, "appr-yes")
    headers = _headers("approve@shreeji.in")
    resp = client.post(f"/approvals/{approval_id}/decide", headers=headers, json={"approved": True})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"
    assert resp.json()["decided_by"]
    # It leaves the pending queue.
    assert all(str(a.id) != approval_id for a in list_approvals(company_id))


def test_sending_back_keeps_the_reason(company):
    approval_id = _start_pending(company, "appr-no")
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
    approval_id = _start_pending(company, "appr-twice")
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
    approval_id = _start_pending(company, "appr-audit")
    headers = _headers("approve@shreeji.in")
    client.post(f"/approvals/{approval_id}/decide", headers=headers, json={"approved": True})
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT action, actor FROM audit_log WHERE item_id = %s", (approval_id,))
        rows = cur.fetchall()
    assert rows and rows[0]["action"] == "approval.approved"
    assert rows[0]["actor"].startswith("user:")


def test_another_company_can_neither_see_nor_decide_it(company):
    approval_id = _start_pending(company, "appr-outsider")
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
    approval_id = _start_pending(company, "appr-restart")

    close_checkpointer()  # as if the process had exited
    rebuilt = build_graph()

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
