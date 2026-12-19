"""Split stored BOQs again, item by item, and embed the new chunks.

    python -m scripts.rechunk_boqs            # every BOQ of every company
    python -m scripts.rechunk_boqs --dry-run  # only say what would be done

For BOQs uploaded before they were split by item. Reads the stored files, so
nothing has to be uploaded again. Safe to repeat.
"""

from __future__ import annotations

import sys
from pathlib import Path

from app.api.planning_routes import store_boq
from app.config import get_settings
from app.db.session import close_pool, connection, tenant
from app.ingest.boq_text import read_boq
from app.ingest.store import embed_missing, rechunk_document
from app.ingest.tables import TableError
from app.tools.search import vector_ready


def main(dry_run: bool = False) -> None:
    # Companies cannot be listed across tenants; the sign-in directory names them.
    with connection() as conn:
        companies = [
            r["company_id"]
            for r in conn.execute("SELECT DISTINCT company_id FROM auth_credentials").fetchall()
        ]
    for company_id in companies:
        with tenant(company_id) as conn:
            docs = conn.execute(
                "SELECT d.id, d.project_id, d.title, d.file_url,"
                " (SELECT count(*) FROM chunks c WHERE c.document_id = d.id) AS chunks"
                " FROM documents d WHERE d.doc_type = 'boq' ORDER BY d.created_at"
            ).fetchall()
        for doc in docs:
            if dry_run:
                print(f"{doc['title']}: {doc['chunks']} chunks now")
                continue
            result = rechunk_document(company_id, doc["id"])
            line = f"{doc['title']}: {doc['chunks']} -> {result.chunks} chunks"
            data = (Path(get_settings().storage_dir) / doc["file_url"]).read_bytes()
            try:
                reading = read_boq(data, doc["file_url"])
                store_boq(company_id, doc["project_id"], doc["id"], reading.items)
                line += f", {len(reading.items)} BOQ items"
                if reading.unread:
                    line += f", check {', '.join(reading.unread)}"
            except TableError as exc:
                line += f", items not read: {exc}"
            print(line)
        if docs and not dry_run and vector_ready():
            print(f"  embedded {embed_missing(company_id)} chunks")


if __name__ == "__main__":
    main(dry_run="--dry-run" in sys.argv[1:])
    close_pool()
