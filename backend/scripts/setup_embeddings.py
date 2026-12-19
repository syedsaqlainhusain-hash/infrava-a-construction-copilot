"""Fetch the embedding model and index documents uploaded before it was there.

    python -m scripts.setup_embeddings            # fetch, then index
    python -m scripts.setup_embeddings --fetch    # fetch only (Docker build)

Safe to run again: files already present and intact are kept, and only chunks
without an embedding are embedded.

The files come from a fixed revision and are checked against the SHA-256 sums
below, so what runs here is exactly what was tested.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import httpx

from app.embeddings import MODEL_FILE, TOKENIZER_FILE, available, model_dir

# bge-m3 (BAAI, MIT), converted to ONNX with 8-bit weights.
BASE = "https://huggingface.co/Xenova/bge-m3/resolve/4de13258303883538bd53b696b452bf8099f0858/"
FILES = {
    MODEL_FILE: (
        "onnx/model_int8.onnx",
        "a206e10e995aa2a833924bcd725ba5dd6c3425cd34bac3cf2b5677cd2a1c51d6",
    ),
    TOKENIZER_FILE: (
        "tokenizer.json",
        "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790",
    ),
}


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch() -> None:
    folder = model_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for name, (remote, expected) in FILES.items():
        target = folder / name
        if target.is_file() and _sha256(target) == expected:
            print(f"{name}: already here")
            continue
        partial = target.with_suffix(target.suffix + ".part")
        print(f"{name}: downloading...", flush=True)
        with (
            httpx.stream("GET", BASE + remote, follow_redirects=True, timeout=60) as resp,
            partial.open("wb") as f,
        ):
            resp.raise_for_status()
            for block in resp.iter_bytes(1024 * 1024):
                f.write(block)
        if _sha256(partial) != expected:
            partial.unlink()
            sys.exit(f"{name}: the download does not match its checksum; nothing was installed.")
        partial.replace(target)
        print(f"{name}: ok ({target.stat().st_size / 1e6:.0f} MB)")


def index_all() -> None:
    from app.db.session import connection
    from app.ingest.store import embed_missing

    # Companies cannot be listed without a tenant (row-level security), so
    # they are found through the sign-in directory, as at login.
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT DISTINCT company_id FROM auth_credentials")
        companies = [r["company_id"] for r in cur.fetchall()]
    done = sum(embed_missing(c) for c in companies)
    print(f"indexed {done} chunk(s) across {len(companies)} company(ies)")


if __name__ == "__main__":
    fetch()
    if "--fetch" not in sys.argv[1:]:
        from app.db.session import close_pool
        from app.tools.search import vector_ready

        try:
            if not available():
                print("SEMANTIC_SEARCH is off; nothing indexed.")
            elif not vector_ready():
                print("This database has no pgvector; nothing indexed.")
            else:
                index_all()
        finally:
            close_pool()
