"""The daily report as a PDF: the same words, laid out to print and forward.

The PDF is made from the report's *text*, not from its data. For an approved
report that text is the one the approver read, so the PDF cannot say anything
they did not approve: no figure is recomputed, rounded or reworded here, only
placed on a page. A report that is not approved is marked DRAFT on every page.

Pure: text in, bytes out. Who may have which report is decided by the caller
(app/delivery.py).
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# One family for Latin and Devanagari: place names and issues arrive in Hindi.
FONTS = Path(__file__).resolve().parents[1] / "assets" / "fonts"
REGULAR, BOLD = "InfravaSans", "InfravaSans-Bold"

INK = colors.HexColor("#17202c")
MUTED = colors.HexColor("#5b6b7c")
RULE = colors.HexColor("#d5dde5")
BRASS = colors.HexColor("#9c651d")
RED = colors.HexColor("#b3303c")

# Sections whose lines end in ": <figure>", shown with the figure on the right.
# Others (issues, information pending) are sentences and may contain a colon.
FIGURE_SECTIONS = ("Work done", "Against plan", "Labour", "Materials", "Equipment")


@dataclass
class Section:
    heading: str
    items: list[str] = field(default_factory=list)


@dataclass
class ReportText:
    title: str
    intro: list[str]
    sections: list[Section]
    closing: list[str]


def parse_report(text: str) -> ReportText:
    """Split the report's text into the parts it was written in.

    Follows the shape app/agents/site_report.render_report writes: a title,
    unindented lines, then headings each followed by "  - " lines. Nothing is
    dropped: a line that fits no pattern is kept as a paragraph.
    """
    lines = text.splitlines()
    title = lines[0].strip() if lines else ""
    intro: list[str] = []
    closing: list[str] = []
    sections: list[Section] = []
    for i, raw in enumerate(lines[1:], start=1):
        line = raw.strip()
        if not line:
            continue
        if raw.startswith("  - ") and sections:
            sections[-1].items.append(raw[4:].strip())
        elif i + 1 < len(lines) and lines[i + 1].startswith("  - "):
            sections.append(Section(line))
        elif sections:
            closing.append(line)
        else:
            intro.append(line)
    return ReportText(title, intro, sections, closing)


@lru_cache(maxsize=1)
def _register_fonts() -> None:
    for name, file in ((REGULAR, "Regular"), (BOLD, "Bold")):
        path = FONTS / f"NotoSansDevanagari-{file}.ttf"
        pdfmetrics.registerFont(TTFont(name, str(path), shapable=True))


def _style(name: str, **kw) -> ParagraphStyle:
    base = {"fontName": REGULAR, "fontSize": 9.5, "leading": 14, "textColor": INK, "shaping": 1}
    return ParagraphStyle(name, **{**base, **kw})


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    # Escaped: site text is data. reportlab reads markup in paragraphs, and an
    # <img> tag in a message must print as text, not fetch a file.
    return Paragraph(escape(text), style)


def _rows(section: Section) -> Table:
    body = _style("body")
    figure = _style("figure", alignment=TA_RIGHT, fontName=BOLD)
    alert = _style("alert", alignment=TA_RIGHT, fontName=BOLD, textColor=RED)
    rows = []
    for item in section.items:
        label, sep, value = item.rpartition(": ")
        if sep and section.heading.startswith(FIGURE_SECTIONS):
            rows.append([_p(label, body), _p(value, alert if "BEHIND" in value else figure)])
        else:
            rows.append([_p(item, body), ""])
    table = Table(rows, colWidths=[108 * mm, 66 * mm])
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    style += [("SPAN", (0, i), (1, i)) for i, row in enumerate(rows) if row[1] == ""]
    table.setStyle(TableStyle(style))
    return table


def render_pdf(text: str, *, company: str, approved_note: str | None) -> bytes:
    """The report as PDF bytes.

    `approved_note` says who approved it and when. None means nobody has: every
    page is then marked as a draft.
    """
    _register_fonts()
    report = parse_report(text)

    def page(canvas, doc) -> None:
        canvas.saveState()
        width, height = A4
        if approved_note is None:
            canvas.setFont(BOLD, 110)
            canvas.setFillColor(colors.HexColor("#f0e4e5"))
            canvas.translate(width / 2, height / 2)
            canvas.rotate(50)
            canvas.drawCentredString(0, -35, "DRAFT")
            canvas.restoreState()
            canvas.saveState()
        canvas.setStrokeColor(BRASS)
        canvas.setLineWidth(2)
        canvas.line(18 * mm, height - 14 * mm, width - 18 * mm, height - 14 * mm)
        canvas.setFont(REGULAR, 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 11 * mm, "Prepared with Infrava from site updates")
        canvas.drawRightString(width - 18 * mm, 11 * mm, f"Page {doc.page}")
        canvas.restoreState()

    story = [
        _p(company, _style("company", textColor=BRASS, fontName=BOLD, fontSize=9)),
        _p(report.title, _style("title", fontName=BOLD, fontSize=16, leading=22, spaceAfter=3)),
        _p(approved_note, _style("ok", textColor=MUTED, fontSize=8.5))
        if approved_note
        else _p(
            "DRAFT - not approved. Figures may change.",
            _style("draft", textColor=RED, fontName=BOLD, fontSize=9),
        ),
        Spacer(1, 4 * mm),
    ]
    story += [_p(line, _style("intro", spaceAfter=4)) for line in report.intro]
    heading = _style(
        "heading",
        fontName=BOLD,
        fontSize=11,
        leading=15,
        spaceBefore=5 * mm,
        spaceAfter=1.5 * mm,
        keepWithNext=1,
    )
    for section in report.sections:
        story += [_p(section.heading, heading), _rows(section)]
    story.append(Spacer(1, 5 * mm))
    story += [_p(line, _style("closing", textColor=MUTED, fontSize=8.5)) for line in report.closing]

    out = io.BytesIO()
    SimpleDocTemplate(
        out,
        pagesize=A4,
        # The page frame adds 6 points inside each margin.
        leftMargin=18 * mm - 6,
        rightMargin=18 * mm - 6,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=report.title,
        author=company,
        creator="Infrava",
    ).build(story, onFirstPage=page, onLaterPages=page)
    return out.getvalue()
