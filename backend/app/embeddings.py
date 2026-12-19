"""Local embeddings for semantic search: bge-m3, run in this process.

bge-m3 is multilingual, so a question in Hindi finds a clause written in
English. It runs on the CPU through ONNX Runtime: no document text leaves the
machine, there is no per-call cost, and PyTorch is not needed.

Agents and tools do not import this module. They call `app.llm.embed()`, which
is the one place models are reached from (rule 6).

The model files are not in the repository (570 MB). Fetch them once with

    python -m scripts.setup_embeddings

Until then `available()` is False and search uses full text only.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from app.config import get_settings

log = logging.getLogger(__name__)

# Changing the model means embedding every chunk again: vectors from two
# models cannot be compared. schema_vector.sql fixes the size at 1024.
DIMENSIONS = 1024
MODEL_FILE = "model.onnx"
TOKENIZER_FILE = "tokenizer.json"
# Chunks are a clause each, well under this. Longer text is cut, not refused.
MAX_TOKENS = 512
BATCH = 8

_lock = threading.Lock()
_loaded: tuple | None = None
_load_failed = False


def model_dir() -> Path:
    return Path(get_settings().embedding_model_dir)


def available() -> bool:
    """True if semantic search is switched on and the model has been fetched."""
    return (
        get_settings().semantic_search
        and not _load_failed
        and (model_dir() / MODEL_FILE).is_file()
        and (model_dir() / TOKENIZER_FILE).is_file()
    )


def _load() -> tuple:
    """Load once per process, on first use: it takes seconds and ~600 MB."""
    global _loaded, _load_failed
    with _lock:
        if _loaded is None:
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer

                tokenizer = Tokenizer.from_file(str(model_dir() / TOKENIZER_FILE))
                tokenizer.enable_truncation(MAX_TOKENS)
                tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
                session = ort.InferenceSession(
                    str(model_dir() / MODEL_FILE), providers=["CPUExecutionProvider"]
                )
            except Exception:
                # Remembered, so a broken install is logged once rather than
                # retried (slowly) on every question.
                _load_failed = True
                raise
            _loaded = (tokenizer, session)
            log.info("embedding model loaded from %s", model_dir())
    return _loaded


def encode(texts: list[str]) -> list[list[float]]:
    """Unit-length vectors, one per text, in order."""
    import numpy as np

    tokenizer, session = _load()
    out: list[list[float]] = []
    for start in range(0, len(texts), BATCH):
        encoded = tokenizer.encode_batch(texts[start : start + BATCH])
        hidden = session.run(
            None,
            {
                "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
            },
        )[0]
        # bge-m3's dense vector is the first token's, normalised.
        dense = hidden[:, 0]
        dense = dense / np.linalg.norm(dense, axis=1, keepdims=True)
        out.extend(dense.astype(float).tolist())
    return out
