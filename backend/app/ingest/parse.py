"""Turn an uploaded file into pages of plain text.

One `Page` per printed page (PDF) or per worksheet (spreadsheet). Page numbers
are 1-based so that a citation reads the way a person would say it: "page 14",
not "page 13".

Text is returned as the file stored it. We do not fix spacing, re-wrap lines or
normalise digits: a specification that says "150 c/c" must still say "150 c/c"
when it reaches the model, or a cited answer stops matching the source.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from pathlib import PurePath


@dataclass(frozen=True)
class Page:
    """One page of a document."""

    number: int
    text: str


class UnsupportedFile(ValueError):
    """Raised for a file type the pipeline cannot read yet."""


def file_hash(data: bytes) -> str:
    """Content hash, used to recognise a file we have already ingested.

    Hashing the bytes rather than the filename means the same drawing uploaded
    twice under two names is stored once, while a genuine revision -- whose
    bytes differ -- is treated as a new document. `documents` has a UNIQUE
    constraint on (project_id, file_hash) that relies on this.
    """
    return hashlib.sha256(data).hexdigest()


def parse_pdf(data: bytes, *, layout: bool = False) -> list[Page]:
    """Extract the text layer of a PDF, one Page per page.

    `layout` reads by position on the page instead of by the order the file
    draws things in. Some programs write a table cell by cell, and only their
    position says which cells make a row.

    Pages with no text layer come back empty rather than raising: a drawing set
    is routinely a mix of vector sheets that carry text and scanned sheets that
    do not. The caller decides what to do with the empty ones (today: skip;
    later: OCR them).
    """
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text(extraction_mode="layout" if layout else "plain") or ""
        except Exception:  # noqa: BLE001 - one bad page must not lose the other 200
            text = ""
        pages.append(Page(number=i, text=text))
    return pages


def parse_xlsx(data: bytes) -> list[Page]:
    """Flatten a spreadsheet to text, one Page per worksheet.

    Cells are joined with tabs and rows with newlines, which keeps a BOQ line
    readable as a unit ("RCC M25 ... m3 ... 142 ... 7800") so a full-text match
    on an item code returns the whole line. Structured BOQ import into
    `boq_items` is a separate step; this is for search.

    Formulas are not evaluated -- the cached value Excel last wrote is used, so
    a number comes from the sheet, never from us recomputing it.
    """
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    pages = []
    try:
        for i, ws in enumerate(wb.worksheets, start=1):
            lines = [ws.title]
            for row in ws.iter_rows(values_only=True):
                # One row, one line: a cell wrapped with Alt+Enter must not split it.
                cells = ["" if c is None else " ".join(str(c).split()) for c in row]
                if any(c.strip() for c in cells):
                    lines.append("\t".join(cells).rstrip())
            pages.append(Page(number=i, text="\n".join(lines)))
    finally:
        wb.close()
    return pages


def parse_text(data: bytes) -> list[Page]:
    """Plain text or markdown: the whole file is one page."""
    return [Page(number=1, text=data.decode("utf-8", errors="replace"))]


_PARSERS = {
    ".pdf": parse_pdf,
    ".xlsx": parse_xlsx,
    ".xlsm": parse_xlsx,
    ".txt": parse_text,
    ".md": parse_text,
}


def parse(data: bytes, filename: str) -> list[Page]:
    """Parse a file by its extension. Raises UnsupportedFile if unknown."""
    suffix = PurePath(filename).suffix.lower()
    parser = _PARSERS.get(suffix)
    if parser is None:
        raise UnsupportedFile(f"Cannot read '{filename}'. Supported: {', '.join(sorted(_PARSERS))}")
    return parser(data)
