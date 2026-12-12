"""Projects, their documents, and asking questions of them.

Every handler takes the company from the signed token (`CurrentUser`) and
nothing else. A project id in the path is still checked against that company
before use -- the row-level security policies would hide another company's
project anyway, but returning 404 rather than an empty answer is clearer, and
it does not confirm that the id exists elsewhere.
"""

from __future__ import annotations

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.agents.documents import answer_question
from app.api.deps import CurrentUser
from app.db.session import tenant
from app.ingest.parse import UnsupportedFile
from app.ingest.store import DOC_TYPES, ingest_document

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


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    language: str = "English"


class CitationOut(BaseModel):
    document: str
    revision: str | None = None
    page: int | None = None
    clause: str | None = None
    text: str


class AskOut(BaseModel):
    found: bool
    answer: str
    citations: list[CitationOut]


def _project_or_404(company_id: UUID, project_id: UUID) -> dict:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, location, client FROM projects WHERE id = %s", (project_id,))
        row = cur.fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    return row


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(user: CurrentUser) -> list[ProjectOut]:
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, location, client FROM projects ORDER BY name")
        rows = cur.fetchall()
    return [
        ProjectOut(id=str(r["id"]), name=r["name"], location=r["location"], client=r["client"])
        for r in rows
    ]


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project_route(body: ProjectIn, user: CurrentUser) -> ProjectOut:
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
    _project_or_404(user.company_id, project_id)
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
) -> UploadOut:
    _project_or_404(user.company_id, project_id)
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

    message = (
        "Already uploaded; nothing re-indexed."
        if result.duplicate
        else f"Indexed {result.chunks} chunks from {result.pages} pages."
    )
    return UploadOut(
        document_id=str(result.document_id),
        pages=result.pages,
        chunks=result.chunks,
        duplicate=result.duplicate,
        message=message,
    )


@router.post("/projects/{project_id}/ask", response_model=AskOut)
def ask(project_id: UUID, body: AskIn, user: CurrentUser) -> AskOut:
    """Answer a question from this project's documents, with citations."""
    project = _project_or_404(user.company_id, project_id)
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
                text=c.text(),
            )
            for c in answer.citations
        ],
    )
