"""Users, project members, project settings, and the integrations panel.

Adding people is an admin's job; putting them on a project is the admin's or
that project's manager's. Nobody can make themselves an admin, and the last
admin of a company cannot be removed, so a company is never left unmanageable.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import CurrentUser, project_or_404
from app.auth import normalize_phone, register_user, set_password, set_phone
from app.config import get_settings
from app.db.session import tenant
from app.permissions import MANAGERS, ROLES, is_admin, require, require_admin

router = APIRouter(tags=["people"])

Role = Literal["site_engineer", "project_manager", "qs", "store_keeper", "admin"]


class UserOut(BaseModel):
    id: str
    name: str
    email: str | None
    phone: str | None
    is_admin: bool


class UserIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    # Optional: people who sign in with Clerk, or only use Telegram, have none.
    password: str | None = Field(default=None, min_length=8, max_length=200)
    phone: str | None = None
    is_admin: bool = False


class UserPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)
    is_admin: bool | None = None


def _user_out(r: dict) -> UserOut:
    return UserOut(
        id=str(r["id"]), name=r["name"], email=r["email"], phone=r["phone"], is_admin=r["is_admin"]
    )


@router.get("/users", response_model=list[UserOut])
def list_users(user: CurrentUser) -> list[UserOut]:
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, email, phone, is_admin FROM users ORDER BY name")
        return [_user_out(r) for r in cur.fetchall()]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserIn, user: CurrentUser) -> UserOut:
    require_admin(user.company_id, user.user_id, "add users")
    from app.demo import is_demo, release_demo_email

    if is_demo(user.company_id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "The demo is for one person. Book a pilot to add your team.",
        )

    def register():
        return register_user(
            user.company_id,
            name=body.name,
            email=str(body.email),
            password=body.password,
            phone=body.phone,
            is_admin=body.is_admin,
        )

    try:
        normalize_phone(body.phone)
        try:
            p = register()
        except psycopg.errors.UniqueViolation:
            # Someone who tried the demo with this email: a real company's
            # invitation wins, and their next sign-in lands here.
            if not release_demo_email(str(body.email)):
                raise
            p = register()
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "That email or phone number is already registered."
        ) from exc
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, name, email, phone, is_admin FROM users WHERE id = %s", (p.user_id,)
        )
        return _user_out(cur.fetchone())


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: UUID, body: UserPatch, user: CurrentUser) -> UserOut:
    """Admins edit anyone; people edit their own name, phone and password."""
    admin = is_admin(user.company_id, user.user_id)
    if user_id != user.user_id and not admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only change your own profile.")
    if body.is_admin is not None and not admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a company admin can change admins.")

    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE id = %s", (user_id,))
        if cur.fetchone() is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
        if body.is_admin is False:
            cur.execute("SELECT count(*) AS n FROM users WHERE is_admin AND id <> %s", (user_id,))
            if cur.fetchone()["n"] == 0:
                raise HTTPException(status.HTTP_409_CONFLICT, "A company needs at least one admin.")
        if body.name is not None:
            cur.execute("UPDATE users SET name = %s WHERE id = %s", (body.name, user_id))
        if body.is_admin is not None:
            cur.execute("UPDATE users SET is_admin = %s WHERE id = %s", (body.is_admin, user_id))

    if "phone" in body.model_fields_set and body.phone:
        from app.demo import is_demo

        if is_demo(user.company_id):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Phone numbers (for Telegram and WhatsApp) are for invited companies, "
                "not the demo.",
            )
    try:
        if "phone" in body.model_fields_set:
            set_phone(user.company_id, user_id, body.phone)
        if body.password:
            set_password(user.company_id, user_id, body.password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "That phone number is already registered."
        ) from exc

    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, email, phone, is_admin FROM users WHERE id = %s", (user_id,))
        return _user_out(cur.fetchone())


# ----------------------------------------------------------------- members


class MemberOut(BaseModel):
    user_id: str
    name: str
    email: str | None
    phone: str | None
    role: str


class MemberIn(BaseModel):
    role: Role


@router.get("/projects/{project_id}/members", response_model=list[MemberOut])
def list_members(project_id: UUID, user: CurrentUser) -> list[MemberOut]:
    project_or_404(user, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT u.id, u.name, u.email, u.phone, m.role FROM project_members m"
            " JOIN users u ON u.id = m.user_id WHERE m.project_id = %s ORDER BY u.name",
            (project_id,),
        )
        rows = cur.fetchall()
    return [
        MemberOut(
            user_id=str(r["id"]), name=r["name"], email=r["email"], phone=r["phone"], role=r["role"]
        )
        for r in rows
    ]


@router.put("/projects/{project_id}/members/{member_id}", response_model=MemberOut)
def set_member(project_id: UUID, member_id: UUID, body: MemberIn, user: CurrentUser) -> MemberOut:
    project_or_404(user, project_id)
    require(user.company_id, user.user_id, project_id, MANAGERS, "manage project members")
    if body.role not in ROLES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown role.")
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, email, phone FROM users WHERE id = %s", (member_id,))
        person = cur.fetchone()
        if person is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
        cur.execute(
            "INSERT INTO project_members (project_id, user_id, role) VALUES (%s, %s, %s)"
            " ON CONFLICT (project_id, user_id) DO UPDATE SET role = EXCLUDED.role",
            (project_id, member_id, body.role),
        )
    return MemberOut(
        user_id=str(person["id"]),
        name=person["name"],
        email=person["email"],
        phone=person["phone"],
        role=body.role,
    )


@router.delete("/projects/{project_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(project_id: UUID, member_id: UUID, user: CurrentUser) -> None:
    project_or_404(user, project_id)
    require(user.company_id, user.user_id, project_id, MANAGERS, "manage project members")
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM project_members WHERE project_id = %s AND user_id = %s",
            (project_id, member_id),
        )
        if cur.rowcount != 1:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a member of this project.")
        cur.execute(
            "UPDATE users SET active_project_id = NULL WHERE id = %s AND active_project_id = %s",
            (member_id, project_id),
        )


# ---------------------------------------------------------- project settings


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    location: str | None = None
    client: str | None = None
    report_recipients: list[EmailStr] | None = Field(default=None, max_length=50)
    # Telegram reminders about this project (app/reminders.py).
    reminders: bool | None = None


class ProjectSettingsOut(BaseModel):
    id: str
    name: str
    location: str | None
    client: str | None
    report_recipients: list[str]
    reminders: bool


@router.get("/projects/{project_id}/settings", response_model=ProjectSettingsOut)
def project_settings(project_id: UUID, user: CurrentUser) -> ProjectSettingsOut:
    project_or_404(user, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM projects WHERE id = %s", (project_id,))
        r = cur.fetchone()
    return ProjectSettingsOut(
        id=str(r["id"]),
        name=r["name"],
        location=r["location"],
        client=r["client"],
        report_recipients=list(r["report_recipients"]),
        reminders=(r["settings"] or {}).get("reminders", True),
    )


@router.patch("/projects/{project_id}", response_model=ProjectSettingsOut)
def update_project(project_id: UUID, body: ProjectPatch, user: CurrentUser) -> ProjectSettingsOut:
    """Rename a project or set who receives its approved daily report."""
    project_or_404(user, project_id)
    require(user.company_id, user.user_id, project_id, MANAGERS, "change project settings")
    fields = body.model_dump(exclude_unset=True)
    if "report_recipients" in fields:
        fields["report_recipients"] = sorted({str(e).lower() for e in body.report_recipients or []})
    reminders = fields.pop("reminders", None)
    if reminders is not None:
        with tenant(user.company_id) as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE projects SET settings = settings"
                " || jsonb_build_object('reminders', %s::boolean) WHERE id = %s",
                (reminders, project_id),
            )
    if fields:
        with tenant(user.company_id) as conn, conn.cursor() as cur:
            for column, value in fields.items():
                # Column names come from the model above, never from input.
                cur.execute(f"UPDATE projects SET {column} = %s WHERE id = %s", (value, project_id))
    return project_settings(project_id, user)


# ------------------------------------------------------------ integrations


class IntegrationStatus(BaseModel):
    name: str
    configured: bool
    detail: str


@router.get("/integrations", response_model=list[IntegrationStatus])
def integrations(user: CurrentUser) -> list[IntegrationStatus]:
    """Which outside services are switched on. Never returns a key or password."""
    require_admin(user.company_id, user.user_id, "see integration settings")
    s = get_settings()
    from app import embeddings
    from app.db.session import database_ready
    from app.tools.search import vector_ready

    db_ok = database_ready()
    vector = db_ok and vector_ready()
    semantic = vector and embeddings.available()
    return [
        IntegrationStatus(
            name="database",
            configured=db_ok,
            detail="PostgreSQL reachable" if db_ok else "PostgreSQL not reachable",
        ),
        IntegrationStatus(
            name="semantic_search",
            configured=semantic,
            detail="bge-m3, run locally"
            if semantic
            else "Full-text search only: this database has no pgvector"
            if not vector
            else "Full-text search only: run python -m scripts.setup_embeddings",
        ),
        IntegrationStatus(
            name="llm",
            configured=bool(s.groq_api_key),
            detail=f"{s.llm_base_url} (router {s.model_router}, writer {s.model_writer})"
            if s.groq_api_key
            else "GROQ_API_KEY not set",
        ),
        IntegrationStatus(
            name="speech_to_text",
            configured=bool(s.groq_api_key),
            detail=s.model_stt if s.groq_api_key else "GROQ_API_KEY not set",
        ),
        IntegrationStatus(
            name="telegram",
            configured=bool(s.telegram_bot_token),
            detail="TELEGRAM_BOT_TOKEN not set"
            if not s.telegram_bot_token
            else "Bot runs with the API"
            if s.run_telegram_bot
            else "Bot token set; start it with: python -m scripts.telegram_bot",
        ),
        IntegrationStatus(
            name="whatsapp",
            configured=s.whatsapp_enabled and bool(s.whatsapp_app_secret),
            detail="Cloud API token, phone number id and app secret set"
            if s.whatsapp_enabled and s.whatsapp_app_secret
            else "Set WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_APP_SECRET",
        ),
        IntegrationStatus(
            name="email",
            configured=s.email_enabled,
            detail=f"SMTP {s.smtp_host}:{s.smtp_port}"
            if s.email_enabled
            else "SMTP_HOST not set; approved reports are not emailed",
        ),
        IntegrationStatus(
            name="tracing",
            configured=s.langfuse_enabled,
            detail=s.langfuse_host
            if s.langfuse_enabled
            else "Langfuse not configured; model calls are not traced",
        ),
        IntegrationStatus(
            name="sign_in",
            configured=bool(s.jwt_secret),
            detail="JWT_SECRET set" if s.jwt_secret else "JWT_SECRET not set",
        ),
    ]
