"""Tests for the ingestion pipeline.

Every case uses text shaped like a real Indian construction document, because
the clause splitter is only as good as its behaviour on genuine numbering and
on the numeric tables that sit next to it.
"""

from __future__ import annotations

import io

import pytest

from app.ingest.chunk import MAX_CHARS, Chunk, chunk_pages
from app.ingest.parse import Page, UnsupportedFile, file_hash, parse, parse_text, parse_xlsx

SPEC = """STRUCTURAL SPECIFICATION - TOWER B
Revision C

5.1 Concrete grade
All structural members shall be of grade M25 unless noted otherwise on the
structural general arrangement drawings.

5.2 Cover to reinforcement
Clear cover to main reinforcement shall be 40 mm for columns and 25 mm for
slabs, measured to the outermost bar.

5.2.1 Cover in aggressive exposure
Where members are exposed to soil, clear cover shall be increased to 50 mm.
"""


def _pages(text: str, number: int = 1) -> list[Page]:
    return [Page(number=number, text=text)]


def test_file_hash_identifies_content_not_name():
    assert file_hash(b"same bytes") == file_hash(b"same bytes")
    assert file_hash(b"rev C") != file_hash(b"rev D")


def test_parse_dispatches_on_extension():
    assert parse(b"hello there, this is a note", "note.txt")[0].text.startswith("hello")
    with pytest.raises(UnsupportedFile):
        parse(b"...", "drawing.dwg")


def test_clause_chunking_keeps_clause_numbers():
    chunks = chunk_pages(_pages(SPEC), "spec")
    clauses = [c.clause for c in chunks if c.clause]
    assert clauses == ["5.1", "5.2", "5.2.1"]
    cover = next(c for c in chunks if c.clause == "5.2")
    assert "40 mm for columns" in cover.content


def test_quantities_are_copied_exactly():
    """Rule 1: a number must survive ingestion unchanged."""
    chunks = chunk_pages(_pages(SPEC), "spec")
    body = " ".join(c.content for c in chunks)
    for figure in ("M25", "40 mm", "25 mm", "50 mm"):
        assert figure in body


def test_numeric_table_rows_are_not_read_as_clauses():
    """A BOQ-style line must not be mistaken for a clause heading."""
    table = """4.1 Measurement of concrete
142.5  1255  1198.2  cement bags issued against theoretical
310.0  71.49  72.1  plaster and sand reconciled for the period
1123.  challan reference for the aggregate delivered on site
142.5  cubic metres of concrete poured at level seven
"""
    chunks = chunk_pages(_pages(table), "spec")
    # Not 1123 (a challan number) and not 142.5 (a quantity).
    assert [c.clause for c in chunks if c.clause] == ["4.1"]


def test_clause_spanning_a_page_break_stays_one_chunk():
    pages = [
        Page(1, "7.1 Curing\nExposed surfaces shall be kept continuously wet"),
        Page(2, "for a period of not less than fourteen days after casting."),
    ]
    chunks = chunk_pages(pages, "spec")
    curing = next(c for c in chunks if c.clause == "7.1")
    assert "fourteen days" in curing.content
    # Cited where the clause begins, which is where a reader looks it up.
    assert curing.page == 1


def test_drawings_are_one_chunk_per_sheet():
    pages = [
        Page(1, "STRUCTURAL GA - LEVEL 7 - Rev C - beam B-412 300x600 - 4 nos 20 dia"),
        Page(2, "STRUCTURAL GA - LEVEL 8 - Rev C - beam B-512 300x600 - 4 nos 16 dia"),
    ]
    chunks = chunk_pages(pages, "drawing")
    assert len(chunks) == 2
    assert [c.page for c in chunks] == [1, 2]
    assert all(c.clause is None for c in chunks)


def test_long_clause_is_split_but_keeps_its_number():
    long_clause = "9.3 Workmanship\n" + ("The contractor shall ensure quality. " * 200)
    chunks = chunk_pages(_pages(long_clause), "spec")
    assert len(chunks) > 1
    assert all(c.clause == "9.3" for c in chunks)
    assert all(len(c.content) <= MAX_CHARS for c in chunks)


def test_spec_without_numbering_still_produces_chunks():
    """A scanned or oddly laid out spec must not silently vanish."""
    prose = "This contract is made between the employer and the contractor " * 5
    chunks = chunk_pages(_pages(prose), "spec")
    assert chunks and all(c.clause is None for c in chunks)


def test_noise_is_dropped():
    chunks = chunk_pages([Page(1, "12"), Page(2, "   ")], "drawing")
    assert chunks == []


def test_xlsx_keeps_a_boq_line_together():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Civil"
    ws.append(["Item", "Description", "Unit", "Qty", "Rate"])
    ws.append(["C-101", "RCC M25 in slabs", "m3", 142, 7800])
    buf = io.BytesIO()
    wb.save(buf)

    pages = parse_xlsx(buf.getvalue())
    assert len(pages) == 1
    line = next(ln for ln in pages[0].text.splitlines() if "C-101" in ln)
    # Code, description, unit, quantity and rate stay on one searchable line.
    for field in ("C-101", "RCC M25 in slabs", "m3", "142", "7800"):
        assert field in line


def test_chunk_is_hashable_and_comparable():
    assert Chunk("text", 1, "5.2") == Chunk("text", 1, "5.2")
    assert parse_text(b"abc")[0].number == 1
