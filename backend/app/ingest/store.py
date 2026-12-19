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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from app.config import get_settings
from app.db.session import tenant
from app.ingest.boq_text import boq_pdf_pages
from app.ingest.chunk import Chunk, chunk_pages
from app.ingest.parse import Page, file_hash, parse
from app.llm import embed
from app.tools.search import to_vector, vector_ready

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


def _read_pages(data: bytes, filename: str, doc_type: str) -> list[Page]:
    if doc_type == "boq" and Path(filename).suffix.lower() == ".pdf":
        return boq_pdf_pages(data)
    return parse(data, filename)


def _insert_chunks(
    cur,
    company_id: UUID,
    project_id: UUID,
    document_id: UUID,
    revision: str | None,
    chunks: list[Chunk],
) -> None:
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


def rechunk_document(company_id: UUID, document_id: UUID) -> IngestResult:
    """Split an already stored file again, after the splitting rules have changed.

    The file itself is read from storage, so nobody has to upload it twice.
    The old chunks go and the new ones arrive in one transaction, and the new
    ones have no vector until `embed_missing` runs.
    """
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT d.project_id, d.doc_type, d.file_url,"
            "       (SELECT max(revision) FROM chunks c WHERE c.document_id = d.id) AS revision"
            " FROM documents d WHERE d.id = %s FOR UPDATE OF d",
            (document_id,),
        )
        doc = cur.fetchone()
        if doc is None:
            raise LookupError(f"No document {document_id} in this company.")
        data = (Path(get_settings().storage_dir) / doc["file_url"]).read_bytes()
        pages = _read_pages(data, doc["file_url"], doc["doc_type"])
        chunks = chunk_pages(pages, doc["doc_type"])
        if not chunks:
            raise ValueError("Nothing readable was found; the old chunks were kept.")
        cur.execute("DELETE FROM chunks WHERE document_id = %s", (document_id,))
        _insert_chunks(cur, company_id, doc["project_id"], document_id, doc["revision"], chunks)
    return IngestResult(document_id, chunks=len(chunks), pages=len(pages), duplicate=False)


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
    pages = _read_pages(data, filename, doc_type)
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

        _insert_chunks(cur, company_id, project_id, document_id, revision, chunks)

    log.info("ingested %s: %d pages, %d chunks", filename, len(pages), len(chunks))
    return IngestResult(document_id, chunks=len(chunks), pages=len(pages), duplicate=False)


# ---------------------------------------------------------------- embeddings

EMBED_BATCH = 32
# One worker: embedding uses every core, and two documents at once would only
# make both slower and the API sluggish.
_embedder = ThreadPoolExecutor(max_workers=1, thread_name_prefix="embed")


def embed_missing(company_id: UUID | str) -> int:
    """Embed this company's chunks that have no vector yet. Returns how many.

    Safe to repeat, and safe to interrupt: what is not done stays findable by
    full text and is picked up next time.
    """
    done = 0
    while True:
        with tenant(company_id) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, content FROM chunks WHERE embedding IS NULL LIMIT %s", (EMBED_BATCH,)
            )
            rows = cur.fetchall()
        vectors = embed([r["content"] for r in rows])
        if not vectors:
            return done
        with tenant(company_id) as conn, conn.cursor() as cur:
            cur.executemany(
                "UPDATE chunks SET embedding = %s::vector WHERE id = %s",
                [(to_vector(v), r["id"]) for v, r in zip(vectors, rows, strict=True)],
            )
        done += len(rows)


def _embed_quietly(company_id: UUID | str) -> None:
    try:
        if vector_ready():
            embed_missing(company_id)
    except Exception:
        log.exception("chunks not embedded; they are still found by full text")


def embed_soon(company_id: UUID | str) -> None:
    """Embed new chunks in the background, so an upload answers at once.

    A long specification takes a minute or more; until it is done, its chunks
    are found by words alone.
    """
    from app import embeddings

    if embeddings.available():
        _embedder.submit(_embed_quietly, company_id)
