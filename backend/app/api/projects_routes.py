"""Projects, their documents, and asking questions of them.

Every handler takes the company from the signed token (`CurrentUser`) and
nothing else. A project id in the path is still checked against that company
before use -- the row-level security policies would hide another company's
project anyway, but returning 404 rather than an empty answer is clearer, and
it does not confirm that the id exists elsewhere.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.agents.documents import answer_question
from app.api.deps import CurrentUser, demo_limit, project_or_404, visible_projects
from app.db.session import tenant
from app.ingest.parse import UnsupportedFile
from app.ingest.store import DOC_TYPES, embed_soon, ingest_document

log = logging.getLogger(__name__)
router = APIRouter(tags=["projects"])

# Drawing sets are large; site photos are not. 64 MiB is generous for a PDF
# set and small enough that one request cannot exhaust memory.
MAX_UPLOAD_BYTES = 64 * 1024 * 1024


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    location: str | None = None
    client: str | None = None


class ProjectOut(BaseModel):
    id: str
    name: str
    location: str | None = None
    client: str | None = None


class DocumentOut(BaseModel):
    id: str
    title: str
    doc_type: str
    discipline: str | None = None
    chunks: int


class UploadOut(BaseModel):
    document_id: str
    pages: int
    chunks: int
    duplicate: bool
    message: str
    boq_items: int = 0
    registered_drawing: str | None = None


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    language: str = "English"


class CitationOut(BaseModel):
    document: str
    revision: str | None = None
    page: int | None = None
    clause: str | None = None
    doc_type: str | None = None
    text: str


class AskOut(BaseModel):
    found: bool
    answer: str
    citations: list[CitationOut]


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(user: CurrentUser) -> list[ProjectOut]:
    rows = visible_projects(user)
    return [
        ProjectOut(id=str(r["id"]), name=r["name"], location=r["location"], client=r["client"])
        for r in rows
    ]


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project_route(body: ProjectIn, user: CurrentUser) -> ProjectOut:
    from app.permissions import require_admin

    require_admin(user.company_id, user.user_id, "add projects")
    from app.demo import DemoLimit, check_new_project

    try:
        check_new_project(user.company_id)
    except DemoLimit as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO projects (company_id, name, location, client)"
            " VALUES (%s, %s, %s, %s) RETURNING id",
            (user.company_id, body.name, body.location, body.client),
        )
        project_id = cur.fetchone()["id"]
    return ProjectOut(
        id=str(project_id), name=body.name, location=body.location, client=body.client
    )


@router.get("/projects/{project_id}/documents", response_model=list[DocumentOut])
def list_documents(project_id: UUID, user: CurrentUser) -> list[DocumentOut]:
    project_or_404(user, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, d.title, d.doc_type, d.discipline,"
            "       count(c.id)::int AS chunks"
            " FROM documents d LEFT JOIN chunks c ON c.document_id = d.id"
            " WHERE d.project_id = %s"
            " GROUP BY d.id ORDER BY d.created_at DESC",
            (project_id,),
        )
        rows = cur.fetchall()
    return [
        DocumentOut(
            id=str(r["id"]),
            title=r["title"],
            doc_type=r["doc_type"],
            discipline=r["discipline"],
            chunks=r["chunks"],
        )
        for r in rows
    ]


@router.post(
    "/projects/{project_id}/documents",
    response_model=UploadOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    project_id: UUID,
    user: CurrentUser,
    file: Annotated[UploadFile, File()],
    doc_type: Annotated[str, Form()],
    title: Annotated[str | None, Form()] = None,
    discipline: Annotated[str | None, Form()] = None,
    revision: Annotated[str | None, Form()] = None,
    drawing_number: Annotated[str | None, Form()] = None,
    revision_date: Annotated[date | None, Form()] = None,
) -> UploadOut:
    project_or_404(user, project_id)
    from app.permissions import PLANNERS, UPLOADERS, require

    if doc_type == "boq":
        require(user.company_id, user.user_id, project_id, PLANNERS, "upload a BOQ")
    else:
        require(user.company_id, user.user_id, project_id, UPLOADERS, "upload documents")
    if doc_type not in DOC_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"doc_type must be one of {sorted(DOC_TYPES)}",
        )

    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )
    if not data:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The file is empty."
        )
    from app.demo import DemoLimit, check_upload

    try:
        check_upload(user.company_id, len(data))
    except DemoLimit as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    try:
        result = ingest_document(
            user.company_id,
            project_id,
            data=data,
            filename=file.filename or "upload",
            doc_type=doc_type,
            title=title,
            discipline=discipline,
            revision=revision,
            uploaded_by=user.user_id,
        )
    except UnsupportedFile as exc:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc)
        ) from exc

    if not result.duplicate:
        embed_soon(user.company_id)

    message = (
        "Already uploaded; nothing re-indexed."
        if result.duplicate
        else f"Indexed {result.chunks} chunks from {result.pages} pages."
    )

    # A BOQ is also read into boq_items, row by row, in code.
    boq_count = 0
    if doc_type == "boq" and not result.duplicate:
        from app.api.planning_routes import store_boq
        from app.ingest.boq_text import read_boq
        from app.ingest.tables import TableError

        try:
            reading = read_boq(data, file.filename or "boq.xlsx")
            boq_count = store_boq(user.company_id, project_id, result.document_id, reading.items)
            message += f" Read {boq_count} BOQ items."
            if reading.unread:
                message += f" Not read, please check: {', '.join(reading.unread)}."
        except TableError as exc:
            message += f" BOQ items not read: {exc}"

    # A drawing with a number and revision goes on the register, and the
    # previous revision of that number is marked superseded.
    registered = None
    if doc_type == "drawing" and drawing_number and revision and not result.duplicate:
        from app.api.planning_routes import register_drawing

        register_drawing(
            user.company_id,
            project_id,
            result.document_id,
            drawing_number=drawing_number,
            revision=revision,
            title=title,
            revision_date=revision_date,
        )
        registered = f"{drawing_number.strip()} rev {revision.strip()}"
        message += f" Registered {registered} as current."

    return UploadOut(
        document_id=str(result.document_id),
        pages=result.pages,
        chunks=result.chunks,
        duplicate=result.duplicate,
        message=message,
        boq_items=boq_count,
        registered_drawing=registered,
    )


@router.post("/projects/{project_id}/ask", response_model=AskOut)
def ask(project_id: UUID, body: AskIn, user: CurrentUser) -> AskOut:
    """Answer a question from this project's documents, with citations."""
    project = project_or_404(user, project_id)
    demo_limit(user.company_id)
    answer = answer_question(
        user.company_id,
        project_id,
        body.question,
        project_name=project["name"],
        language=body.language,
    )
    return AskOut(
        found=answer.found,
        answer=answer.text,
        citations=[
            CitationOut(
                document=c.document,
                revision=c.revision,
                page=c.page,
                clause=c.clause,
                doc_type=c.doc_type,
                text=c.text(),
            )
            for c in answer.citations
        ],
    )
