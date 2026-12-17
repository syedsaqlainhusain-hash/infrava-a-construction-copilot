"""Create a demo company, user and project, with a specification to ask about.

    python -m scripts.seed_demo

Safe to run twice: it reuses the demo company if it is already there, and
re-uploading the specification is a no-op because documents are keyed by
content hash.

The specification below is written for the demo. It is not a real project
document, and the clause numbers are illustrative.
"""

from __future__ import annotations

from app.auth import register_user
from app.db.provision import create_company, create_project
from app.db.session import close_pool, connection, tenant
from app.ingest.store import ingest_document

EMAIL = "ananya@shreeji.in"
PASSWORD = "site-office-2026"
COMPANY = "Shreeji Developers"
PROJECT = "Riverside - Tower B"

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


def main() -> None:
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT user_id, company_id FROM auth_credentials WHERE email = %s", (EMAIL,))
        existing = cur.fetchone()

    if existing:
        company_id = existing["company_id"]
        print(f"demo company already exists ({company_id})")
        # Companies seeded before admins existed: make the demo user admin.
        with tenant(company_id) as conn, conn.cursor() as cur:
            cur.execute("UPDATE users SET is_admin = true WHERE id = %s", (existing["user_id"],))
        with tenant(company_id) as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM projects WHERE name = %s", (PROJECT,))
            row = cur.fetchone()
        project_id = row["id"] if row else create_project(company_id, PROJECT, location="Pune")
    else:
        company_id = create_company(COMPANY)
        register_user(company_id, name="Ananya Rao", email=EMAIL, password=PASSWORD)
        project_id = create_project(company_id, PROJECT, location="Pune")
        print(f"created company {company_id} and user {EMAIL}")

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
        state = "already indexed" if result.duplicate else f"{result.chunks} chunks indexed"
        print(f"  {title}: {state}")
        if doc_type == "drawing" and not result.duplicate:
            from app.api.planning_routes import register_drawing

            register_drawing(
                company_id,
                project_id,
                result.document_id,
                drawing_number="S-204",
                revision="C",
                title=title,
            )

    # Demo norms, clearly labelled. A real project's come from its own mix
    # designs or rate analysis (docs/decisions.md); these let the demo run.
    from app.api.materials_routes import NormIn, _upsert_norms

    _upsert_norms(
        company_id,
        project_id,
        [
            NormIn(
                activity="RCC M25",
                aliases=["slab casting", "slab pour", "column casting"],
                material="Cement",
                qty_per_unit=8,
                unit="bag",
                work_unit="m3",
                source="DEMO VALUE - replace with your mix design",
            ),
            NormIn(
                activity="RCC M25",
                material="Sand",
                qty_per_unit=0.42,
                unit="m3",
                work_unit="m3",
                source="DEMO VALUE - replace with your mix design",
            ),
            NormIn(
                activity="RCC M25",
                material="Aggregate",
                qty_per_unit=0.84,
                unit="m3",
                work_unit="m3",
                source="DEMO VALUE - replace with your mix design",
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
        ],
    )
    print("  demo consumption norms: set (labelled DEMO VALUE)")

    print()
    print(f"project id : {project_id}")
    print(f"sign in as : {EMAIL} / {PASSWORD}")


if __name__ == "__main__":
    try:
        main()
    finally:
        close_pool()
