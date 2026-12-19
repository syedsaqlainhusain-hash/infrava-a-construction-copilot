"""Create a demo company, user and project, with a specification to ask about.

    python -m scripts.seed_demo

Safe to run twice: it reuses the demo company if it is already there, and
re-uploading the specification is a no-op because documents are keyed by
content hash.

The sample content is in app/demo.py, shared with the demo companies that
visitors get when they sign up.
"""

from __future__ import annotations

from app.agents.graph import close_checkpointer
from app.agents.site_report import site_date
from app.auth import register_user
from app.db.provision import create_company, create_project
from app.db.session import close_pool, connection, tenant
from app.demo import seed_activity, seed_documents, seed_norms
from app.ingest.store import embed_missing
from app.tools.search import vector_ready

EMAIL = "ananya@shreeji.in"
PASSWORD = "site-office-2026"
COMPANY = "Shreeji Developers"
PROJECT = "Riverside - Tower B"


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

    seed_documents(company_id, project_id)
    if vector_ready():
        embed_missing(company_id)
    print("  specification and drawing S-204 rev C: indexed")
    seed_norms(company_id, project_id)
    print("  demo consumption norms: set (labelled DEMO VALUE)")
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM site_updates WHERE project_id = %s LIMIT 1", (project_id,))
        used = cur.fetchone() is not None
    if used:
        print("  sample site updates: skipped, this project already has updates")
    else:
        seed_activity(company_id, project_id, PROJECT, site_date())
        print("  two days of sample site updates, one report waiting for approval")

    print()
    print(f"project id : {project_id}")
    print(f"sign in as : {EMAIL} / {PASSWORD}")


if __name__ == "__main__":
    try:
        main()
    finally:
        close_checkpointer()
        close_pool()
