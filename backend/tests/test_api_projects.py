"""The authenticated API: projects, uploads and questions."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.auth import register_user
from app.db.provision import create_company
from app.db.session import database_ready
from app.main import app

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)

client = TestClient(app)

SPEC = b"""STRUCTURAL SPECIFICATION - TOWER B

5.2 Cover to reinforcement
Clear cover to main reinforcement shall be 40 mm for columns and 25 mm for
slabs, measured to the outermost bar.
"""

PASSWORD = "site-office-2026"


def _signed_in(company_name: str, email: str) -> dict[str, str]:
    """Create a company with one user and return an Authorization header."""
    company_id = create_company(company_name)
    register_user(company_id, name="Ananya Rao", email=email, password=PASSWORD)
    resp = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture(scope="module")
def headers():
    return _signed_in("Shreeji Developers (api)", "api@shreeji.in")


@pytest.fixture(scope="module")
def project_id(headers):
    resp = client.post("/projects", json={"name": "Riverside Tower B"}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_every_project_route_needs_a_token():
    assert client.get("/projects").status_code == 401
    assert client.post("/projects", json={"name": "x"}).status_code == 401
    assert client.get("/auth/me").status_code == 401


def test_a_rubbish_token_is_refused():
    bad = {"Authorization": "Bearer not.a.token"}
    assert client.get("/auth/me", headers=bad).status_code == 401


def test_wrong_password_is_401_and_says_nothing_useful():
    resp = client.post(
        "/auth/login", json={"email": "api@shreeji.in", "password": "wrong-password"}
    )
    assert resp.status_code == 401
    assert "Incorrect email or password" in resp.json()["detail"]


def test_me_returns_the_signed_in_user(headers):
    body = client.get("/auth/me", headers=headers).json()
    assert body["email"] == "api@shreeji.in"
    assert body["name"] == "Ananya Rao"


def test_upload_then_list_then_ask(headers, project_id, monkeypatch):
    upload = client.post(
        f"/projects/{project_id}/documents",
        headers=headers,
        files={"file": ("spec.txt", SPEC, "text/plain")},
        data={"doc_type": "spec", "title": "Structural specification", "revision": "C"},
    )
    assert upload.status_code == 201, upload.text
    assert upload.json()["chunks"] >= 1
    assert upload.json()["duplicate"] is False

    listed = client.get(f"/projects/{project_id}/documents", headers=headers).json()
    assert listed[0]["title"] == "Structural specification"
    assert listed[0]["chunks"] >= 1

    # The model is faked: this asserts the route's wiring and citation shape,
    # not the quality of a model's prose.
    from app.agents.documents import Answer, Citation

    def fake_answer(company_id, project, question, **kwargs):
        return Answer(
            found=True,
            text="40 mm for columns.",
            citations=[
                Citation(
                    chunk_id=listed[0]["id"],
                    document="Structural specification",
                    revision="C",
                    page=1,
                    clause="5.2",
                )
            ],
        )

    monkeypatch.setattr("app.api.projects_routes.answer_question", fake_answer)
    asked = client.post(
        f"/projects/{project_id}/ask",
        headers=headers,
        json={"question": "clear cover for columns"},
    )
    assert asked.status_code == 200, asked.text
    body = asked.json()
    assert body["found"] is True
    assert body["citations"][0]["clause"] == "5.2"
    assert "cl. 5.2" in body["citations"][0]["text"]


def test_uploading_the_same_file_twice_is_not_an_error(headers, project_id):
    again = client.post(
        f"/projects/{project_id}/documents",
        headers=headers,
        files={"file": ("spec-again.txt", SPEC, "text/plain")},
        data={"doc_type": "spec"},
    )
    assert again.status_code == 201
    assert again.json()["duplicate"] is True
    assert again.json()["chunks"] == 0


def test_an_unreadable_file_type_is_refused(headers, project_id):
    resp = client.post(
        f"/projects/{project_id}/documents",
        headers=headers,
        files={"file": ("plan.dwg", b"binary", "application/octet-stream")},
        data={"doc_type": "drawing"},
    )
    assert resp.status_code == 415


def test_an_empty_file_is_refused(headers, project_id):
    resp = client.post(
        f"/projects/{project_id}/documents",
        headers=headers,
        files={"file": ("empty.txt", b"", "text/plain")},
        data={"doc_type": "spec"},
    )
    assert resp.status_code == 422


def test_another_company_cannot_touch_this_project(project_id):
    """The decisive test: a valid token for the wrong company gets nothing."""
    outsider = _signed_in("Rival Infra (api)", "rival@rival.in")

    assert client.get(f"/projects/{project_id}/documents", headers=outsider).status_code == 404
    assert (
        client.post(
            f"/projects/{project_id}/ask",
            headers=outsider,
            json={"question": "clear cover for columns"},
        ).status_code
        == 404
    )
    # And their own project list is empty, not everyone's.
    assert client.get("/projects", headers=outsider).json() == []
