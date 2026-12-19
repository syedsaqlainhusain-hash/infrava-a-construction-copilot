"""From the public pilot form to a company of the customer's own."""

from __future__ import annotations

import io
import time

import pytest
from openpyxl import load_workbook

from app import pilot_sheet, pilots
from app.api import pilots_routes
from app.auth import authenticate, create_token, register_user
from app.config import get_settings
from app.db.provision import create_company
from app.db.session import connection, platform, tenant
from tests.test_demo import _visitor, clerk_users, client, pytestmark  # noqa: F401

OWNER = "owner@infrava.in"


@pytest.fixture
def owner(clerk_users, monkeypatch):  # noqa: F811
    monkeypatch.setenv("PLATFORM_OWNERS", f"someone@else.in, {OWNER.upper()}")
    get_settings.cache_clear()
    pilots_routes._sent.clear()
    with platform() as conn:
        conn.execute("DELETE FROM pilot_requests")
    return _visitor(clerk_users, "u_owner", OWNER)


def _ask(email="asha@skyline.in", **over):
    body = {
        "company_name": "Skyline Infra",
        "contact_name": "Asha Patil",
        "contact_role": "Project Manager",
        "email": email,
        "project_name": "Skyline Tower 3",
        "location": "Pune",
    }
    return client.post("/pilots", json=body | over)


def test_an_approved_customer_gets_an_empty_company_of_their_own(owner, clerk_users):  # noqa: F811
    assert _ask().status_code == 201
    (request,) = client.get("/pilots", headers=owner).json()
    assert request["status"] == "new"
    done = client.post(f"/pilots/{request['id']}/approve", json={}, headers=owner)
    assert done.status_code == 200, done.text

    asha = _visitor(clerk_users, "u_asha", "asha@skyline.in")
    me = client.get("/auth/me", headers=asha).json()
    assert (me["company"], me["is_admin"], me["is_demo"]) == ("Skyline Infra", True, False)
    assert me["is_platform_owner"] is False
    (project,) = client.get("/projects", headers=asha).json()
    assert (project["name"], project["location"]) == ("Skyline Tower 3", "Pune")
    assert client.get(f"/projects/{project['id']}/documents", headers=asha).json() == []
    # And they can do what a demo cannot: add their people.
    added = client.post("/users", headers=asha, json={"name": "Ravi", "email": "ravi@skyline.in"})
    assert added.status_code == 201


def test_someone_who_tried_the_demo_moves_to_their_own_company(owner, clerk_users):  # noqa: F811
    meera = _visitor(clerk_users, "u_meera", "meera@apex.in")
    assert client.get("/auth/me", headers=meera).json()["is_demo"] is True
    _ask("Meera@Apex.in", company_name="Apex")
    (request,) = client.get("/pilots", headers=owner).json()
    client.post(
        f"/pilots/{request['id']}/approve",
        headers=owner,
        json={"company_name": "Apex Builders LLP", "project_name": "Apex Heights"},
    )
    me = client.get("/auth/me", headers=meera).json()
    assert (me["company"], me["is_demo"]) == ("Apex Builders LLP", False)
    assert [p["name"] for p in client.get("/projects", headers=meera).json()] == ["Apex Heights"]


def test_only_the_owner_signed_in_with_clerk_can_decide(owner, clerk_users):  # noqa: F811
    _ask()
    (request,) = client.get("/pilots", headers=owner).json()
    stranger = _visitor(clerk_users, "u_nosy", "nosy@visitor.in")
    for headers in (stranger, {}):
        code = 404 if headers else 401
        assert client.get("/pilots", headers=headers).status_code == code
        assert client.get("/pilots/export.xlsx", headers=headers).status_code == code
        url = f"/pilots/{request['id']}/approve"
        assert client.post(url, json={}, headers=headers).status_code == code

    # A company admin can add any address with a password they chose. That
    # must not make them Infrava's owner.
    cid = create_company("Sly")
    pilots.release_demo_email(OWNER)
    register_user(cid, name="Sly", email=OWNER, password="chosen-by-sly")
    sly = {"Authorization": f"Bearer {create_token(authenticate(OWNER, 'chosen-by-sly'))}"}
    assert client.get("/auth/me", headers=sly).json()["is_platform_owner"] is False
    assert client.get("/pilots", headers=sly).status_code == 404


def test_requests_are_invisible_to_ordinary_connections(owner):
    _ask()
    cid = create_company("Curious")
    for opened in (connection(), tenant(cid)):
        with opened as conn:
            assert conn.execute("SELECT * FROM pilot_requests").fetchall() == []


def test_approving_twice_makes_one_company(owner):
    _ask("twice@x.in")
    (request,) = client.get("/pilots", headers=owner).json()
    url = f"/pilots/{request['id']}/approve"
    assert client.post(url, json={}, headers=owner).status_code == 200
    assert client.post(url, json={}, headers=owner).status_code == 409


def test_an_email_in_a_real_company_is_refused_and_the_request_waits(owner):
    cid = create_company("Already Here")
    register_user(cid, name="Dev", email="dev@here.in")
    _ask("dev@here.in")
    (request,) = client.get("/pilots", headers=owner).json()
    r = client.post(f"/pilots/{request['id']}/approve", json={}, headers=owner)
    assert r.status_code == 409 and "already belongs" in r.json()["detail"]
    assert client.get("/pilots", headers=owner).json()[0]["status"] == "new"


def test_a_declined_request_is_kept_and_can_be_approved_later(owner):
    _ask("later@x.in")
    (request,) = client.get("/pilots", headers=owner).json()
    r = client.post(f"/pilots/{request['id']}/decline", headers=owner)
    assert r.json()["status"] == "declined"
    r = client.post(f"/pilots/{request['id']}/approve", json={}, headers=owner)
    assert r.json()["status"] == "approved"


def test_the_public_form_is_checked_and_limited(owner):
    assert _ask(email="not-an-email").status_code == 422
    assert _ask(company_name="  ").status_code == 422
    assert _ask(website="http://spam").status_code == 201  # a bot is told nothing
    assert _ask("same@x.in").status_code == 201
    assert _ask("SAME@x.in").status_code == 201  # asking again is one request
    assert len(client.get("/pilots", headers=owner).json()) == 1
    codes = [_ask(f"p{n}@x.in").status_code for n in range(6)]
    assert codes[-1] == 429


def test_the_workbook_follows_requests_and_keeps_what_was_written_by_hand(owner, tmp_path):
    path = tmp_path / "requests.xlsx"
    _ask("one@x.in", company_name='=HYPERLINK("http://evil","click")')
    pilot_sheet.write_workbook(path, pilots.list_requests())

    wb = load_workbook(path)
    ws = wb.active
    names = [c.value for c in ws[1]]
    company = ws.cell(2, names.index("Company") + 1)
    assert company.data_type == "s"  # text, not a live formula
    ws.cell(1, len(names) + 1, "My notes")
    ws.cell(2, len(names) + 1, "call on Monday")
    wb.save(path)

    (request,) = client.get("/pilots", headers=owner).json()
    pilots.decline(request["id"], decided_by=OWNER)
    _ask("two@x.in")
    pilot_sheet.write_workbook(path, pilots.list_requests())
    ws = load_workbook(path).active
    assert ws.max_row == 3
    assert ws.cell(2, names.index("Status") + 1).value == "Declined"
    assert ws.cell(2, len(names) + 1).value == "call on Monday"
    assert ws.cell(3, names.index("Email") + 1).value == "two@x.in"
    assert list(tmp_path.iterdir()) == [path]


def test_an_open_workbook_is_written_once_it_is_closed(owner, tmp_path, monkeypatch):
    path = tmp_path / "requests.xlsx"
    monkeypatch.setenv("PILOT_REQUESTS_XLSX", str(path))
    get_settings.cache_clear()
    monkeypatch.setattr(pilot_sheet, "RETRY_SECONDS", 0.01)
    real, calls = pilot_sheet.os.replace, []

    def locked_twice(a, b):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("open in Excel")
        real(a, b)

    monkeypatch.setattr(pilot_sheet.os, "replace", locked_twice)
    _ask("open@x.in")
    for _ in range(200):
        if path.exists() and not pilot_sheet._running:
            break
        time.sleep(0.02)
    assert load_workbook(path).active.max_row == 2


def test_download(owner):
    _ask("dl@x.in")
    r = client.get("/pilots/export.xlsx", headers=owner)
    assert load_workbook(io.BytesIO(r.content)).active.max_row == 2
