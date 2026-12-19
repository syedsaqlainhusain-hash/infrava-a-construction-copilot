"""A BOQ split into items, and a PDF's items read without guessing."""

from __future__ import annotations

import io
from decimal import Decimal

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

from app.agents.documents import USE, _render_sources, _select
from app.ingest.boq_text import boq_groups, boq_pdf_pages, parse_boq_pages, read_boq
from app.ingest.chunk import chunk_pages
from app.ingest.parse import Page, parse_xlsx
from app.ingest.tables import TableError
from app.tools.search import Hit

HEADER = "Item Description Unit Qty Rate (INR) Amount (INR)"


def _boq(*lines: str) -> list[Page]:
    return [Page(1, "\n".join(["Bill of Quantities, Tower C", HEADER, *lines]))]


def _pdf(rows: list[list], repeat: int = 1) -> bytes:
    buf = io.BytesIO()
    table = Table(rows, colWidths=[35, 210, 45, 60, 60, 80], repeatRows=repeat)
    SimpleDocTemplate(buf, pagesize=A4).build([table])
    return buf.getvalue()


def test_each_item_is_a_chunk_that_carries_its_headings():
    pages = _boq(
        "CONCRETE",
        "3.1 RCC M25 in footings cum 45.00 7,800 3,51,000",
        "3.2 RCC M25 in columns cum 28.00 8,200 2,29,600",
        "Subtotal 5,80,600",
    )
    chunks = chunk_pages(pages, "boq")
    assert [c.clause for c in chunks] == ["3.1", "3.2", None]
    # Each number beside its own column's name, so a rate cannot be read as a quantity.
    assert chunks[1].content == (
        "CONCRETE\nItem: 3.2\nDescription: RCC M25 in columns\nUnit: cum\n"
        "Qty: 28.00\nRate (INR): 8,200\nAmount (INR): 2,29,600"
    )
    assert "5,80,600" in chunks[2].content


def test_numbers_are_copied_exactly():
    reading = parse_boq_pages(_boq("5.1 Plaster 12 mm, CM 1:4 sqm 1,250.50 185 2,31,342.50"))
    (item,) = reading.items
    assert (item.item_code, item.description, item.unit) == ("5.1", "Plaster 12 mm, CM 1:4", "sqm")
    assert item.quantity == Decimal("1250.50")
    assert item.rate_inr == Decimal(185)
    assert item.amount_inr == Decimal("231342.50")
    assert reading.unread == []


def test_a_wrapped_description_does_not_start_new_items():
    reading = parse_boq_pages(
        _boq(
            "3.1 Providing and laying reinforced concrete of",
            "M25 grade with 53 grade cement and",
            "20 mm aggregate, in footings cum 45 7,800 3,51,000",
            "3.2 Brickwork cum 10 6,900 69,000",
        )
    )
    assert [i.item_code for i in reading.items] == ["3.1", "3.2"]
    assert reading.items[0].description == (
        "Providing and laying reinforced concrete of M25 grade with 53 grade cement and"
        " 20 mm aggregate, in footings"
    )


def test_rows_that_are_not_clear_are_listed_not_guessed():
    reading = parse_boq_pages(
        _boq(
            "1.1 Excavation cum 120 350 42,000",
            "1.2 Formwork panels 45 600 27,000",  # no unit we know
            "1.3 Backfilling cum 80 210",  # is 210 the rate or the amount?
            "1.4 Anti-termite treatment sqm 100 50 50,000",  # 100 x 50 is 5,000
            "1.5 Dewatering, rate to be quoted",  # nothing to read
        )
    )
    assert [i.item_code for i in reading.items] == ["1.1"]
    assert reading.unread == ["1.2", "1.3", "1.4"]


def test_a_row_whose_columns_are_not_certain_is_indexed_as_printed():
    (chunk,) = [c for c in chunk_pages(_boq("1.3 Backfilling cum 80 210"), "boq") if c.clause]
    assert chunk.content == f"{HEADER}\n1.3 Backfilling cum 80 210"


def test_a_quantity_without_rates_is_read():
    (item,) = parse_boq_pages(_boq("1.1 Excavation cum 120")).items
    assert (item.quantity, item.rate_inr, item.amount_inr) == (Decimal(120), None, None)


def test_quantity_printed_before_the_unit():
    page = Page(1, "S.No Description Qty Unit Rate Amount\n1 Excavation 120 cum 350 42,000")
    (item,) = parse_boq_pages([page]).items
    assert (item.quantity, item.unit, item.amount_inr) == (Decimal(120), "cum", Decimal(42000))


def test_sub_rows_stay_with_their_item_and_parents_give_context():
    pages = _boq(
        "3 Reinforced concrete of grade M25 including curing",
        "3.1 In footings cum 45 7,800 3,51,000",
        "4 Brickwork in cement mortar 1:6",
        "a) 230 mm thick cum 10 6,900 69,000",
        "b) 115 mm thick sqm 20 900 18,000",
    )
    chunks = {c.clause: c.content for c in chunk_pages(pages, "boq")}
    assert "grade M25 including curing" in chunks["3.1"]
    assert "230 mm" in chunks["4"] and "115 mm" in chunks["4"]
    assert parse_boq_pages(pages).unread == ["4"]  # two quantities under one number


def test_a_boq_typed_in_capitals():
    pages = _boq(
        "1 PROVIDING AND LAYING PCC 1:4:8",
        "BELOW FOOTINGS cum 18 5,200 93,600",
        "2 BRICKWORK IN CEMENT MORTAR cum 10 6,900 69,000",
    )
    items = parse_boq_pages(pages).items
    assert [i.description for i in items] == [
        "PROVIDING AND LAYING PCC 1:4:8 BELOW FOOTINGS",
        "BRICKWORK IN CEMENT MORTAR",
    ]


def test_a_real_pdf_over_several_pages():
    style = getSampleStyleSheet()["BodyText"]
    rows = [["Item", "Description", "Unit", "Qty", "Rate", "Amount"]]
    for n in range(1, 61):
        text = f"Providing and fixing door shutter type D{n} with frame, hinges and all fittings"
        rows.append([f"{n}", Paragraph(text, style), "nos", f"{n}", "1,000", f"{n * 1000:,}"])
    data = _pdf(rows)
    pages = boq_pdf_pages(data)
    assert len(pages) > 1
    reading = read_boq(data, "doors.pdf")
    assert [i.item_code for i in reading.items] == [str(n) for n in range(1, 61)]
    assert reading.items[59].quantity == 60
    assert reading.items[59].description.endswith("D60 with frame, hinges and all fittings")
    assert reading.unread == []
    assert [c.clause for c in chunk_pages(pages, "boq")] == [str(n) for n in range(1, 61)]


def test_page_numbers_are_not_items():
    pages = [
        Page(1, f"{HEADER}\n1 Excavation cum 120 350 42,000\n2 PCC cum 18 5,200 93,600\n3"),
        Page(2, f"4\n{HEADER}\n3\nBrickwork in cement\nmortar cum 10 6,900 69,000\nPage 2 of 2"),
    ]
    items = parse_boq_pages(pages).items
    assert [(i.item_code, i.description) for i in items] == [
        ("1", "Excavation"),
        ("2", "PCC"),
        ("3", "Brickwork in cement mortar"),
    ]


def test_a_pdf_drawn_column_by_column_is_read_by_position():
    from reportlab.pdfgen import canvas

    rows = [
        ["Item", "Description", "Unit", "Qty", "Rate", "Amount"],
        ["1.1", "Excavation", "cum", "120", "350", "42,000"],
        ["1.2", "PCC 1:4:8", "cum", "18", "5,200", "93,600"],
    ]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for col, x in enumerate([40, 90, 300, 350, 410, 480]):
        for row, cells in enumerate(rows):
            c.drawString(x, 750 - 20 * row, cells[col])
    c.save()
    items = read_boq(buf.getvalue(), "cols.pdf").items
    assert [(i.item_code, i.quantity) for i in items] == [("1.1", 120), ("1.2", 18)]


def test_a_scan_says_so():
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.showPage()
    c.save()
    with pytest.raises(TableError, match="scan"):
        read_boq(buf.getvalue(), "scan.pdf")


def test_spreadsheet_items_sections_and_wrapped_cells():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Item No", "Description", "Unit", "Qty", "Rate", "Amount"])
    ws.append(["", "Substructure", "", "", "", ""])
    ws.append(["BQ/1", "RCC M25\nin footings", "cum", 45, 7800, 351000])
    ws.append(["BQ/2", "PCC", "cum", 5, 5000, 25000])
    ws.append(["", "Total", "", "", "", 376000])
    buf = io.BytesIO()
    wb.save(buf)
    chunks = chunk_pages(parse_xlsx(buf.getvalue()), "boq")
    by_item = {c.clause: c.content for c in chunks}
    assert "Substructure" in by_item["BQ/1"]
    assert (
        "Description: RCC M25 in footings\nUnit: cum\nQty: 45\nRate: 7800\nAmount: 351000"
        in (by_item["BQ/1"])
    )
    assert "BQ/2" in by_item  # short, and kept
    assert "376000" in by_item[None]


def test_no_line_of_a_boq_is_lost():
    pages = _boq(
        "PART ONE",
        "1 Earthwork",
        "1.1 Excavation cum 120 350 42,000",
        "depth up to 1.5 m",
        "Total 42,000",
        "Note: rates exclude GST.",
    )
    kept = " ".join(line for g in boq_groups(pages) for line in [*g.lines, *g.context])
    for line in pages[0].text.splitlines():
        assert line == HEADER or line in kept


def test_text_without_a_table_is_still_searchable():
    text = "Rates for the work are in the attached schedule, which the contractor shall price."
    chunks = chunk_pages([Page(1, text)], "boq")
    assert [c.content for c in chunks] == [text]


def _hit(n: int, content: str, doc_type: str = "boq") -> Hit:
    return Hit(n, 1, "BOQ", doc_type, None, None, 1, f"1.{n}", content, 1.0)


def test_many_short_items_reach_the_writer_but_long_clauses_stay_few():
    assert len(_select([_hit(n, "x" * 100) for n in range(20)])) == 20
    assert len(_select([_hit(n, "x" * 1400) for n in range(20)])) == USE


def test_a_boq_item_is_cited_as_an_item():
    assert _hit(2, "x").cite() == "BOQ, page 1, item 1.2"
    assert _hit(2, "x", "spec").cite() == "BOQ, page 1, cl. 1.2"
    assert 'item="1.2"' in _render_sources([_hit(2, "x")])[0]
