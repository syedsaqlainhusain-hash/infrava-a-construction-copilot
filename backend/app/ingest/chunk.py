"""Split parsed pages into the pieces that get indexed and cited.

A chunk is the unit a citation points at, so the split is chosen to match how
construction people refer to a document:

- specifications and contracts -> one chunk per numbered clause, because an
  engineer asks "what does clause 5.2 say", and an answer must be able to
  name that clause;
- drawings -> one chunk per sheet (title block plus notes), because a drawing
  is referred to by sheet and revision, never by paragraph;
- minutes of meeting -> one chunk per numbered item;
- a BOQ -> one chunk per item, cited by its item number, with the column
  headings and section it stands under repeated above it: "28.00 8,200" means
  nothing without "Qty  Rate";
- anything else -> fixed-size pieces on paragraph boundaries.

Chunks never overlap (a BOQ's repeated headings aside). Overlap is a common retrieval trick, but it would let the
same sentence be cited under two different clause numbers, and CLAUDE.md rule 2
requires a citation to identify exactly one place in the source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.ingest.boq_text import boq_groups
from app.ingest.parse import Page

# A clause heading: "5.2 Concrete", "5.2.1 Cover", "7. Workmanship",
# "Clause 12.4 Testing".
#
# Two guards keep document data out of the clause numbering. The heading must
# be followed by a letter, so a numeric table row ("142.5  1255  ...") cannot
# match. And the leading number is capped at two digits, because a line like
# "1123. challan reference for the aggregate" is a record, not clause 1123 --
# specifications do not run past 99 top-level clauses, while challan, invoice
# and drawing numbers routinely do.
CLAUSE_RE = re.compile(
    r"^[ \t]{0,8}(?:clause[ \t]+)?(\d{1,2}\.\d+(?:\.\d+){0,3}|\d{1,2}\.)[ \t)]+(?=[A-Za-z])",
    re.IGNORECASE,
)

# Chunks longer than this are split further. Long enough to hold a full clause
# with its sub-points, short enough that a retrieved chunk is mostly relevant.
MAX_CHARS = 1500

# Below this a chunk is noise: a page number, a stray header, an empty sheet.
MIN_CHARS = 40

CLAUSE_DOC_TYPES = {"spec", "contract", "mom"}
SHEET_DOC_TYPES = {"drawing"}


@dataclass(frozen=True)
class Chunk:
    """One indexed, citable piece of a document."""

    content: str
    page: int | None = None
    clause: str | None = None


def _split_long(text: str, limit: int = MAX_CHARS) -> list[str]:
    """Break text that exceeds `limit`, preferring paragraph then line breaks.

    Splitting mid-sentence is a last resort: a chunk that starts halfway
    through a requirement reads as a different requirement.
    """
    text = text.strip()
    if len(text) <= limit:
        return [text] if text else []

    parts: list[str] = []
    remaining = text
    while len(remaining) > limit:
        window = remaining[:limit]
        # Prefer a blank line, then a line break, then a space.
        cut = window.rfind("\n\n")
        if cut < limit // 2:
            cut = window.rfind("\n")
        if cut < limit // 2:
            cut = window.rfind(" ")
        if cut < limit // 2:
            cut = limit
        piece = remaining[:cut].strip()
        if piece:
            parts.append(piece)
        remaining = remaining[cut:].strip()
    if remaining:
        parts.append(remaining)
    return parts


def _by_clause(pages: list[Page]) -> list[Chunk]:
    """Group lines into clauses, carrying each clause across page breaks.

    A clause that runs over a page boundary is one chunk, cited at the page it
    started on -- which is where a reader would look it up.
    """
    chunks: list[Chunk] = []
    clause: str | None = None
    start_page: int | None = None
    buffer: list[str] = []

    def flush() -> None:
        if not buffer:
            return
        body = "\n".join(buffer).strip()
        for piece in _split_long(body):
            if len(piece) >= MIN_CHARS:
                chunks.append(Chunk(content=piece, page=start_page, clause=clause))
        buffer.clear()

    for page in pages:
        for line in page.text.splitlines():
            match = CLAUSE_RE.match(line)
            if match:
                flush()
                clause = match.group(1).rstrip(".")
                start_page = page.number
            elif start_page is None:
                # Front matter, before the first numbered clause.
                start_page = page.number
            buffer.append(line)
    flush()
    return chunks


def _by_sheet(pages: list[Page]) -> list[Chunk]:
    """One chunk per sheet. Oversized sheets are split but keep their page."""
    chunks: list[Chunk] = []
    for page in pages:
        for piece in _split_long(page.text):
            if len(piece) >= MIN_CHARS:
                chunks.append(Chunk(content=piece, page=page.number))
    return chunks


def _by_boq_item(pages: list[Page]) -> list[Chunk]:
    """One chunk per BOQ item; the title, totals and notes are chunks of their own."""
    groups = boq_groups(pages)
    if not any(g.code or g.quantity_lines for g in groups):
        return _by_sheet(pages)  # no items recognised: still searchable, as sheets
    chunks: list[Chunk] = []
    for group in groups:
        body = "\n".join(group.lines)
        short = len(body) < MIN_CHARS
        # A short heading is already above each of its items. A short item or
        # total is kept however short it is.
        if short and (group.is_context or not (group.code or group.quantity_lines or group.tail)):
            continue
        for piece in _split_long(group.text()):
            chunks.append(Chunk(content=piece, page=group.page, clause=group.code))
    return chunks


def chunk_pages(pages: list[Page], doc_type: str) -> list[Chunk]:
    """Split parsed pages according to the document's type.

    `doc_type` matches the CHECK constraint on `documents.doc_type`.
    """
    if doc_type == "boq":
        return _by_boq_item(pages)
    if doc_type in CLAUSE_DOC_TYPES:
        chunks = _by_clause(pages)
        # A spec with no detectable numbering (a scan, or an unusual layout)
        # still has to be searchable, so fall back to sheet-sized pieces
        # rather than returning nothing.
        if any(c.clause for c in chunks):
            return chunks
        return _by_sheet(pages)
    return _by_sheet(pages)
