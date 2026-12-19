"""Demo companies: what a visitor who signs up gets.

Someone who signs up and has not been invited by a company gets a company of
their own, marked `is_demo`, with one sample project already filled in: a
specification and drawing to ask about, consumption norms, a plan, two days of
site updates and a report waiting for approval. They can try every part of
Infrava and see nobody else's data, because a demo company is an ordinary
tenant behind the same row-level security as a real one.

What a demo company cannot do, because a stranger is behind it:

* send email (approving a report records it, but nothing leaves);
* add people or phone numbers (so it cannot claim a real person's email or
  number before their company invites them);
* call the model more than `demo_daily_model_calls` times a day, upload more
  than `DEMO_MAX_DOCUMENTS` documents, or make more than `DEMO_MAX_PROJECTS`
  projects.

If a real company later invites the same email, the invitation wins: the
demo account lets go of the email (`release_demo_email`) and the person's
next sign-in lands in the real company.

The sample content is written for the demo. It is not a real project's, and
the figures are labelled as demo values where they would matter.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from uuid import UUID

from app.auth import Principal, register_user
from app.config import get_settings
from app.db.provision import create_company, create_project
from app.db.session import connection, tenant

DEMO_PROJECT = "Riverside - Tower B (sample)"
DEMO_MAX_DOCUMENTS = 15
DEMO_MAX_UPLOAD_BYTES = 10 * 1024 * 1024
DEMO_MAX_PROJECTS = 3


class DemoLimit(Exception):
    """A demo company has reached one of its limits. The message says which."""


# ------------------------------------------------------------ sample content

SPEC = b"""STRUCTURAL SPECIFICATION - RIVERSIDE TOWER B
Revision C

5.1 Concrete grade
All structural members shall be of grade M25 unless noted otherwise on the
structural general arrangement drawings. Grade M30 shall be used for the raft
and for all columns below the podium level.

5.2 Cover to reinforcement
Clear cover to main reinforcement shall be 40 mm for columns, 25 mm for slabs
and 30 mm for beams, measured to the outermost bar.

5.2.1 Cover in aggressive exposure
Where members are in contact with soil or exposed to sewage, clear cover shall
be increased to 50 mm.

6.3 Cement
Ordinary Portland Cement of grade 53 conforming to IS 269 shall be used. Each
consignment shall be accompanied by the manufacturer's test certificate.

7.1 Curing
Exposed concrete surfaces shall be kept continuously wet for a period of not
less than fourteen days after casting. Curing compound may be used only with
the written approval of the Engineer.

8.4 Tolerance on cover
The permissible tolerance on clear cover is plus 10 mm and minus 0 mm.
"""

DRAWING = b"""STRUCTURAL GENERAL ARRANGEMENT - LEVEL 7 - RIVERSIDE TOWER B
Drawing S-204, Revision C, dated 02 December 2026.

Beam B-412: 300 x 600 overall. Bottom reinforcement 4 nos 20 dia.
Top reinforcement 2 nos 16 dia. Stirrups 8 dia two legged at 150 c/c,
closing to 100 c/c over a length of 900 mm at each support.

Beam B-413: 300 x 450 overall. Bottom reinforcement 3 nos 16 dia.
Slab S-7A: 150 thick, 10 dia at 150 c/c both ways.
"""


def _norms():
    from app.api.materials_routes import NormIn

    mix = "DEMO VALUE - replace with your mix design"
    return [
        NormIn(
            activity="RCC M25",
            aliases=["slab casting", "slab pour", "column casting"],
            material="Cement",
            qty_per_unit=8,
            unit="bag",
            work_unit="m3",
            source=mix,
        ),
        NormIn(
            activity="RCC M25",
            material="Sand",
            qty_per_unit=0.42,
            unit="m3",
            work_unit="m3",
            source=mix,
        ),
        NormIn(
            activity="RCC M25",
            material="Aggregate",
            qty_per_unit=0.84,
            unit="m3",
            work_unit="m3",
            source=mix,
        ),
        NormIn(
            activity="Brickwork 230",
            aliases=["brickwork"],
            material="Bricks",
            qty_per_unit=500,
            unit="nos",
            work_unit="m3",
            source="DEMO VALUE - replace with your rate analysis",
        ),
    ]


def _updates(day1: date, day2: date) -> list[tuple[datetime, str, dict]]:
    """Two days of site updates, as a site engineer would send them.

    The extracted items are written out here, exactly as the text says, so
    seeding calls no model and the numbers are the ones in the text.
    """
    from app.agents.site_report import SITE_TZ

    def at(day: date, hour: int) -> datetime:
        return datetime.combine(day, time(hour, 0), tzinfo=SITE_TZ)

    return [
        (
            at(day1, 9),
            "Cement 400 bags received, challan 7781. 10 masons, 18 helpers on site.",
            {
                "materials": [
                    {
                        "material": "Cement",
                        "movement": "received",
                        "quantity": 400,
                        "unit": "bag",
                        "challan_no": "7781",
                    }
                ],
                "manpower": [{"trade": "Mason", "count": 10}, {"trade": "Helper", "count": 18}],
            },
        ),
        (
            at(day1, 18),
            "L7 slab casting done, 18 cum RCC M25. Cement 150 bags issued.",
            {
                "work_done": [
                    {
                        "activity": "RCC M25",
                        "location": "Level 7 slab",
                        "quantity": 18,
                        "unit": "m3",
                    }
                ],
                "materials": [
                    {"material": "Cement", "movement": "issued", "quantity": 150, "unit": "bag"}
                ],
            },
        ),
        (
            at(day2, 10),
            "Sand delivery late by 4 hours, brickwork started after lunch. 8 masons, 12 helpers.",
            {
                "manpower": [{"trade": "Mason", "count": 8}, {"trade": "Helper", "count": 12}],
                "issues": [{"description": "Sand delivery late by 4 hours", "impact": "delay"}],
            },
        ),
        (
            at(day2, 18),
            "Brickwork 230 at level 5, 6 cum done. Bricks 3200 nos issued.",
            {
                "work_done": [
                    {
                        "activity": "Brickwork 230",
                        "location": "Level 5",
                        "quantity": 6,
                        "unit": "m3",
                    }
                ],
                "materials": [
                    {"material": "Bricks", "movement": "issued", "quantity": 3200, "unit": "nos"}
                ],
            },
        ),
    ]


def seed_documents(company_id: UUID, project_id: UUID) -> None:
    """The specification and drawing, the drawing on the register. Idempotent."""
    from app.api.planning_routes import register_drawing
    from app.ingest.store import ingest_document

    for data, filename, doc_type, title in (
        (SPEC, "structural-spec.txt", "spec", "Structural specification"),
        (DRAWING, "ga-level-7.txt", "drawing", "Structural GA - Level 7"),
    ):
        result = ingest_document(
            company_id,
            project_id,
            data=data,
            filename=filename,
            doc_type=doc_type,
            title=title,
            revision="C",
        )
        if doc_type == "drawing" and not result.duplicate:
            register_drawing(
                company_id,
                project_id,
                result.document_id,
                drawing_number="S-204",
                revision="C",
                title=title,
            )


def seed_norms(company_id: UUID, project_id: UUID) -> None:
    from app.api.materials_routes import _upsert_norms

    _upsert_norms(company_id, project_id, _norms())


def seed_activity(company_id: UUID, project_id: UUID, project_name: str, today: date) -> None:
    """A plan, two days of updates before `today`, and the second day's report
    waiting for approval."""
    from app.agents.report_approval import submit_for_approval
    from app.agents.site_report import build_report, handle_site_update, render_report
    from app.api.planning_routes import PlanRowIn, _upsert_plan

    day1, day2 = today - timedelta(days=2), today - timedelta(days=1)
    _upsert_plan(
        company_id,
        project_id,
        [
            PlanRowIn(on_date=day1, activity="RCC M25", quantity=20, unit="m3"),
            PlanRowIn(on_date=day2, activity="Brickwork 230", quantity=8, unit="m3"),
        ],
    )
    for when, text, extracted in _updates(day1, day2):
        handle_site_update(
            company_id,
            project_id,
            text=text,
            project_name=project_name,
            sender_name="Site engineer (sample)",
            when=when,
            chat_json_fn=lambda *a, _e=extracted, **k: _e,
            chat_fn=lambda *a, **k: "",
        )
    draft = render_report(
        build_report(company_id, project_id, day2), project_name=project_name, on_date=day2
    )
    submit_for_approval(company_id, project_id, day2, draft=draft)


# ------------------------------------------------------------ demo companies


def is_demo(company_id: UUID) -> bool:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT is_demo FROM companies WHERE id = %s", (company_id,))
        row = cur.fetchone()
    return bool(row and row["is_demo"])


def create_demo_company(email: str, name: str, today: date | None = None) -> Principal:
    """A new demo company with its sample project, its one user its admin."""
    from app.agents.site_report import SITE_TZ
    from app.ingest.store import embed_soon

    company_id = create_company(f"{name} (demo)")
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("UPDATE companies SET is_demo = true WHERE id = %s", (company_id,))
    principal = register_user(company_id, name=name, email=email, is_admin=True)
    project_id = create_project(company_id, DEMO_PROJECT, location="Pune", client="Sample client")
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO audit_log (company_id, actor, action, item_type, item_id)"
            " VALUES (%s, %s, 'demo.created', 'company', %s)",
            (company_id, f"user:{principal.user_id}", company_id),
        )
    seed_documents(company_id, project_id)
    embed_soon(company_id)
    seed_norms(company_id, project_id)
    seed_activity(company_id, project_id, DEMO_PROJECT, today or datetime.now(SITE_TZ).date())
    return principal


def release_demo_email(email: str) -> bool:
    """Free an email held by a demo account, so a real company can invite it.

    Returns True if a demo account let go of it. A real company's user is
    never touched.
    """
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT user_id, company_id FROM auth_credentials WHERE lower(email) = lower(%s)",
            (email,),
        )
        row = cur.fetchone()
    if row is None or not is_demo(row["company_id"]):
        return False
    with connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM clerk_links WHERE user_id = %s", (row["user_id"],))
        cur.execute("DELETE FROM auth_credentials WHERE user_id = %s", (row["user_id"],))
    with tenant(row["company_id"]) as conn, conn.cursor() as cur:
        # users.email is unique across companies too; the demo user keeps
        # their sample data under a placeholder address nobody can sign in as.
        cur.execute(
            "UPDATE users SET email = %s WHERE id = %s",
            (f"released-{row['user_id']}@demo.invalid", row["user_id"]),
        )
        cur.execute(
            "INSERT INTO audit_log (company_id, actor, action, item_type, item_id)"
            " VALUES (%s, 'system', 'demo.email_released', 'user', %s)",
            (row["company_id"], row["user_id"]),
        )
    return True


# ------------------------------------------------------------ limits


def spend_model_call(company_id: UUID) -> None:
    """Count one model-backed request; refuse once a demo company's day is used up.

    Real companies are not limited here.
    """
    if not is_demo(company_id):
        return
    from app.agents.site_report import SITE_TZ

    limit = get_settings().demo_daily_model_calls
    today = datetime.now(SITE_TZ).date()
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO model_usage (company_id, day, calls) VALUES (%s, %s, 1)"
            " ON CONFLICT (company_id, day) DO UPDATE SET calls = model_usage.calls + 1"
            " RETURNING calls",
            (company_id, today),
        )
        calls = cur.fetchone()["calls"]
        if calls > limit:
            # Keep the counter at the limit rather than counting refusals.
            cur.execute(
                "UPDATE model_usage SET calls = %s WHERE company_id = %s AND day = %s",
                (limit, company_id, today),
            )
            raise DemoLimit(
                f"The demo allows {limit} questions and updates a day, and today's are used up. "
                "Come back tomorrow, or book a pilot for your own projects."
            )


def check_upload(company_id: UUID, size: int) -> None:
    if not is_demo(company_id):
        return
    if size > DEMO_MAX_UPLOAD_BYTES:
        raise DemoLimit(
            f"In the demo, files can be up to {DEMO_MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM documents")
        if cur.fetchone()["n"] >= DEMO_MAX_DOCUMENTS:
            raise DemoLimit(f"The demo holds up to {DEMO_MAX_DOCUMENTS} documents.")


def check_new_project(company_id: UUID) -> None:
    if not is_demo(company_id):
        return
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM projects")
        if cur.fetchone()["n"] >= DEMO_MAX_PROJECTS:
            raise DemoLimit(f"The demo allows up to {DEMO_MAX_PROJECTS} projects.")
