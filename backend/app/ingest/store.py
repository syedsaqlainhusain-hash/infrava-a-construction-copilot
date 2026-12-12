"""Put a document into the database: file -> pages -> chunks -> rows.

This is the step that joins the pure parsing code to storage. It runs inside a
tenant-scoped transaction, so the document, its chunks and its drawing-register
entry are all written under one company or none of them are.

Re-uploading the same file is not an error. Sites send the same drawing set
repeatedly over WhatsApp and email, and a pipeline that doubled its chunks
every time would quietly poison retrieval -- the same clause returned four
times, crowding out the clause that actually answers the question.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from app.config import get_settings
from app.db.session import tenant
from app.ingest.chunk import chunk_pages
from app.ingest.parse import file_hash, parse

log = logging.getLogger(__name__)

DOC_TYPES = {"drawing", "spec", "boq", "contract", "mom", "letter", "other"}


@dataclass(frozen=True)
class IngestResult:
    document_id: UUID
    chunks: int
    pages: int
    duplicate: bool


def _store_file(company_id: UUID, project_id: UUID, digest: str, filename: str, data: bytes) -> str:
    """Write the bytes to disk and return the path recorded in the database.

    Named by content hash: two uploads of the same file write the same path,
    and a file can never be overwritten by different content under the same
    name.
    """
    suffix = Path(filename).suffix.lower()
    relative = Path(str(company_id)) / str(project_id) / f"{digest}{suffix}"
    absolute = Path(get_settings().storage_dir) / relative
    absolute.parent.mkdir(parents=True, exist_ok=True)
    if not absolute.exists():
        absolute.write_bytes(data)
    return relative.as_posix()


def ingest_document(
    company_id: UUID,
    project_id: UUID,
    *,
    data: bytes,
    filename: str,
    doc_type: str,
    title: str | None = None,
    discipline: str | None = None,
    revision: str | None = None,
    uploaded_by: UUID | None = None,
) -> IngestResult:
    """Parse, chunk and store one document. Idempotent per (project, content)."""
    if doc_type not in DOC_TYPES:
        raise ValueError(f"doc_type must be one of {sorted(DOC_TYPES)}, got {doc_type!r}")

    digest = file_hash(data)
    pages = parse(data, filename)
    chunks = chunk_pages(pages, doc_type)

    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM documents WHERE project_id = %s AND file_hash = %s",
            (project_id, digest),
        )
        existing = cur.fetchone()
        if existing:
            log.info("document already ingested (%s); skipping", filename)
            return IngestResult(existing["id"], chunks=0, pages=len(pages), duplicate=True)

        file_url = _store_file(company_id, project_id, digest, filename, data)
        cur.execute(
            "INSERT INTO documents"
            " (company_id, project_id, doc_type, title, discipline, file_url,"
            "  file_hash, uploaded_by)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                company_id,
                project_id,
                doc_type,
                title or Path(filename).stem,
                discipline,
                file_url,
                digest,
                uploaded_by,
            ),
        )
        document_id = cur.fetchone()["id"]

        # executemany keeps a 500-page specification to one round trip per
        # batch rather than one per clause.
        if chunks:
            cur.executemany(
                "INSERT INTO chunks"
                " (company_id, project_id, document_id, page, clause, revision, content)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [
                    (company_id, project_id, document_id, c.page, c.clause, revision, c.content)
                    for c in chunks
                ],
            )

    log.info("ingested %s: %d pages, %d chunks", filename, len(pages), len(chunks))
    return IngestResult(document_id, chunks=len(chunks), pages=len(pages), duplicate=False)
