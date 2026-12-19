"""A BOQ as text -> one group of lines per item. No model involved.

A BOQ is asked about by item ("what is the rate for 3.2"), so an item is what
must be found and cited, not the sheet it is printed on. `boq_groups` splits
the text of a BOQ into items, and is used twice: by `chunk.py` to index them,
and by `parse_boq_pages` to read a PDF's items into `boq_items`.

Two layouts reach this module. A spreadsheet row has its cells separated by
tabs, so which cell is the item number is known. A PDF row is one line of
words, so an item is recognised by how its line starts and ends, and the
guards below keep "40 mm thick..." on a wrapped line from becoming item 40.

Reading numbers out of a PDF line is strict: the line must end in a known unit
and exactly the number columns its heading row names. A row that does not is
returned as unread, for a person to check, never guessed at (rule 1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import PurePath

from app.ingest.boq import BOQ_COLUMNS, BoqItem, parse_boq
from app.ingest.parse import Page, parse_pdf
from app.ingest.tables import TableError, find_columns, header_key, read_sheets, to_number
from app.tools.reconciliation import UNIT_NAMES

# Units a BOQ uses that reconciliation has no need to convert.
_OTHER_UNITS = [
    "ls",
    "l.s",
    "l.s.",
    "lumpsum",
    "job",
    "set",
    "sets",
    "each",
    "ea",
    "cft",
    "sft",
    "sqft",
    "sq.ft",
    "rft",
    "pair",
    "pairs",
    "point",
    "points",
    "month",
    "months",
    "day",
    "days",
    "hour",
    "hours",
    "hrs",
]
_UNIT = "|".join(
    re.escape(u) for u in sorted({*UNIT_NAMES, *_OTHER_UNITS}, key=lambda u: (-len(u), u))
)
_NUM = r"₹?\d[\d,]*(?:\.\d+)?"
UNIT_THEN_QTY = re.compile(
    rf"^(?P<text>.*?)(?:^|\s)(?P<unit>{_UNIT})\s+(?P<nums>{_NUM}(?:\s+{_NUM})*)$", re.IGNORECASE
)
QTY_THEN_UNIT = re.compile(
    rf"^(?P<text>.*?)(?:^|\s)(?P<qty>{_NUM})\s+(?P<unit>{_UNIT})(?P<nums>(?:\s+{_NUM})*)$",
    re.IGNORECASE,
)
_TWO_NUMBERS = re.compile(rf"\s{_NUM}\s+{_NUM}$")

_CODE = r"(?:[A-Z]{1,2}[-.]?)?\d{1,3}(?:\.\d{1,3}){0,4}[a-z]?|[A-Z]"
_CODE_LINE = re.compile(rf"^(?P<code>{_CODE})[.)]?\s+(?P<rest>[A-Za-z(].*)$")
_CODE_CELL = re.compile(rf"^(?:{_CODE})[.)]?$")
# An item number alone on its line: how a PDF comes out when the description
# beside it wraps. `_join_codes` puts it back in front of its description.
_BARE_CODE = re.compile(r"^(?:[A-Z]{1,2}[-.]?)?\d{1,3}(?:\.\d{1,3}){0,4}[a-z]?[.)]?$")
# Grades and standards start wrapped lines too: "M25 grade", "Fe500 bars", "IS 456".
_NOT_A_CODE = re.compile(r"^(?:M|FE|IS|CM)[-.]?\d", re.IGNORECASE)
# "40 mm thick", "53 grade cement": the number belongs to the sentence above.
_MEASURE = re.compile(
    rf"^(?:{_UNIT}|mm|cm|km|grade|dia|thick|coats?|x|years?|weeks?)(?![\w])", re.IGNORECASE
)
_TAIL = re.compile(
    r"^(?:sub[\s-]*total|grand\s+total|total|notes?\b|carried|brought|add\b|gst\b)", re.IGNORECASE
)
_PAGE_FOOTER = re.compile(r"^page\s+\d+(?:\s*(?:of|/)\s*\d+)?$", re.IGNORECASE)

# A parent item's wording repeated above its sub-items; long ones are cut.
MAX_CONTEXT = 400


@dataclass
class BoqGroup:
    """One BOQ item (or the title, or the totals and notes) and its context."""

    page: int
    line: int
    code: str | None = None
    lines: list[str] = field(default_factory=list)
    quantity_lines: list[int] = field(default_factory=list)  # indexes into `lines`
    context: list[str] = field(default_factory=list)  # section, parent item
    header: str | None = None
    columns: tuple[str, ...] = ()  # unit, quantity, rate, amount in printed order
    tail: bool = False
    is_context: bool = False  # already repeated above the items it heads

    def text(self) -> str:
        """What is indexed, and what the model reads.

        Every value is put beside its own column's name wherever the columns
        are certain. "cum 310.00 6,900" under a heading row leaves the model to
        count columns, and it has answered with a quantity when asked the rate.
        The values are the ones printed; only the labels are added.
        """
        labelled = _label_cells(self) if self.header and "\t" in self.header else _label_row(self)
        if labelled:
            return "\n".join([*self.context, *labelled])
        head = [" ".join(self.header.split())] if self.header else []
        return "\n".join([*self.context, *head, *(line.strip() for line in self.lines)])


def _header_columns(line: str) -> tuple[str, ...]:
    """The unit and number columns, in order, if this line is a BOQ heading row."""
    if "\t" in line:
        found = find_columns(line.split("\t"), BOQ_COLUMNS)
    else:
        words = header_key(line).split()
        names = {
            "description": {"description", "particulars"},
            "unit": {"unit", "units", "uom"},
            "quantity": {"qty", "quantity"},
            "rate": {"rate"},
            "amount": {"amount", "total"},
        }
        found = {
            name: next(i for i, w in enumerate(words) if w in synonyms)
            for name, synonyms in names.items()
            if synonyms & set(words)
        }
        # A sentence can mention all three; a heading row is short and has no more.
        if len(words) > 16:
            return ()
    if not {"description", "unit", "quantity"} <= set(found):
        return ()
    numeric = [n for n in found if n in {"unit", "quantity", "rate", "amount"}]
    return tuple(sorted(numeric, key=found.__getitem__))


def _quantity_match(line: str, columns: tuple[str, ...]) -> re.Match[str] | None:
    qty_first = columns and columns.index("quantity") < columns.index("unit")
    return (QTY_THEN_UNIT if qty_first else UNIT_THEN_QTY).match(line)


def _label_cells(group: BoqGroup) -> list[str]:
    """Spreadsheet rows as 'Rate (INR): 6900', one cell to a line."""
    names = (group.header or "").split("\t")
    out: list[str] = []
    for line in group.lines:
        for i, cell in enumerate(line.split("\t")):
            name = names[i].strip() if i < len(names) else ""
            if cell.strip():
                out.append(f"{name}: {cell.strip()}" if name else cell.strip())
    return out


_PRINTED_NAMES = {
    "quantity": re.compile(r"\b(?:qty|quantity)\b\.?(?:\s*\([^)]*\))?", re.IGNORECASE),
    "rate": re.compile(r"\b(?:unit\s+)?rate\b(?:\s*\([^)]*\))?", re.IGNORECASE),
    "amount": re.compile(r"\b(?:total\s+)?(?:amount|total)\b(?:\s*\([^)]*\))?", re.IGNORECASE),
}


def _label_row(group: BoqGroup) -> list[str]:
    """A PDF row as labelled lines, or [] when its columns are not certain."""
    row = _read_row(group)
    if row is None:
        return []
    out = [f"Item: {group.code}"] if group.code else []
    out += [f"Description: {row.description}", f"Unit: {row.unit}"]
    for column, written in row.written.items():
        printed = _PRINTED_NAMES[column].search(group.header or "")
        out.append(f"{printed[0] if printed else column.capitalize()}: {written}")
    return out


class _Reader:
    """Walks the lines of a BOQ, keeping the headings that apply to the next item."""

    def __init__(self) -> None:
        self.groups: list[BoqGroup] = []
        self.new_sheet()

    def new_sheet(self) -> None:
        """Forget the headings: a worksheet has its own."""
        self.header: str | None = None
        self.columns: tuple[str, ...] = ()
        self.cells: dict[str, int] = {}
        self.section: BoqGroup | None = None
        self.parents: dict[str, BoqGroup] = {}
        self.last_top: int | None = None

    @property
    def current(self) -> BoqGroup | None:
        return self.groups[-1] if self.groups else None

    def _start(self, page: int, number: int, code: str | None, **kwargs) -> BoqGroup:
        group = BoqGroup(
            page=page, line=number, code=code, header=self.header, columns=self.columns, **kwargs
        )
        heads = [self.section] if self.section else []
        if code:
            parent = max((p for p in self.parents if _is_under(code, p)), key=len, default=None)
            if parent:
                heads.append(self.parents[parent])
        for head in heads:
            head.is_context = True
            group.context.append(" ".join(head.lines)[:MAX_CONTEXT])
        self.groups.append(group)
        return group

    def _code(self, line: str, has_quantity: bool) -> str | None:
        if "\t" in line:
            cells = line.split("\t")
            if "item_code" in self.cells:
                i = self.cells["item_code"]
                return cells[i].strip().rstrip(".)") or None if i < len(cells) else None
            first = cells[0].strip()
            return first.rstrip(".)") if _CODE_CELL.match(first) else None

        match = _CODE_LINE.match(line)
        if not match:
            return None
        code, rest = match["code"], match["rest"]
        if code.isalpha():  # "A CONCRETE WORK", not "A coat of primer"
            return code if rest.isupper() else None
        if _NOT_A_CODE.match(code) or _MEASURE.match(rest):
            return None
        if code[0].isdigit():
            # Out of sequence and with no quantity of its own, it is a number
            # inside a description that happened to start a line.
            top = int(re.match(r"\d+", code)[0])
            follows = self.last_top is None or top == 1 or 0 <= top - self.last_top <= 3
            if "." not in code and top == self.last_top:
                follows = False
            if not follows and not has_quantity:
                return None
            self.last_top = top
        return code

    def _has_quantity(self, line: str) -> bool:
        if "\t" not in line:
            return _quantity_match(line, self.columns) is not None
        cells = line.split("\t")
        if "quantity" in self.cells:
            i = self.cells["quantity"]
            return i < len(cells) and to_number(cells[i]) is not None
        return any(to_number(c) is not None for c in cells[1:])

    def read(self, page: int, number: int, raw: str) -> None:
        line = raw.rstrip() if "\t" in raw else raw.strip()
        plain = " ".join(line.split())
        if not plain or _PAGE_FOOTER.match(plain):
            return

        columns = _header_columns(line)
        if columns:
            self.header, self.columns = line, columns
            self.cells = find_columns(line.split("\t"), BOQ_COLUMNS) if "\t" in line else {}
            return

        current = self.current
        if current and current.page != page and "\t" in line:
            current = None  # another worksheet

        if _TAIL.match(plain):
            if current is None or not current.tail:
                current = self._start(page, number, None, tail=True)
            current.lines.append(line)
            return

        has_quantity = self._has_quantity(line)
        code = self._code(line, has_quantity)
        if code:
            group = self._start(page, number, code)
            group.lines.append(line)
            if has_quantity:
                group.quantity_lines.append(0)
            else:
                self.parents[code] = group
            return

        waiting = (
            current is not None
            and not current.tail
            and current.code is not None
            # Still open: its first line carried no quantity, so what follows
            # is the rest of its wording, or its sub-rows (a), (b)...
            and 0 not in current.quantity_lines
        )
        if has_quantity and self.header:
            if not waiting:
                current = self._start(page, number, None)
            current.lines.append(line)
            current.quantity_lines.append(len(current.lines) - 1)
            return

        in_sheet = "\t" in raw or bool(self.cells)
        # In a BOQ typed in capitals, capitals do not mark a heading.
        shouting = bool(current and current.code and current.lines[0].isupper())
        heading = not waiting and (in_sheet or (plain.isupper() and not shouting))
        if heading and self.header:
            self.section = None
            self.section = self._start(page, number, None)
            self.section.lines.append(plain)
            return
        if current is None:
            current = self._start(page, number, None)
        current.lines.append(line)


def _is_under(code: str, parent: str) -> bool:
    """3.1 is under 3, and A1 is under A; 31 is not under 3."""
    if code == parent or not code.startswith(parent):
        return False
    following = code[len(parent)]
    return following in ".-" or (parent.isalpha() and following.isdigit())


def _drop_page_number(lines: list[str]) -> list[str]:
    """Blank a bare number that opens or closes a page."""
    out = list(lines)
    printed = [i for i, line in enumerate(lines) if line.strip()]
    for i in {*printed[:1], *printed[-1:]}:
        if lines[i].strip().isdecimal() and len(printed) > 1:
            out[i] = ""
    return out


def _join_codes(lines: list[str]) -> list[str]:
    """Put an item number printed alone back in front of its description.

    Only when words follow it. The joined line then has to pass the same checks
    as any other item line. The emptied line is kept blank so that line numbers
    stay true.
    """
    out = list(lines)
    for i in range(len(lines) - 1):
        code, following = lines[i].strip(), lines[i + 1].strip()
        if _BARE_CODE.match(code) and following[:1].isalpha() and not _header_columns(following):
            out[i], out[i + 1] = "", f"{code} {following}"
    return out


def boq_groups(pages: list[Page]) -> list[BoqGroup]:
    """Split a BOQ's text into items, in order. Every line of it is in some group."""
    reader = _Reader()
    for page in pages:
        lines = page.text.splitlines()
        if "\t" in page.text:
            reader.new_sheet()
        else:
            lines = _join_codes(_drop_page_number(lines))
        for number, raw in enumerate(lines, start=1):
            reader.read(page.number, number, raw)
    return reader.groups


@dataclass(frozen=True)
class BoqReading:
    items: list[BoqItem]
    unread: list[str]  # item numbers a person should check


def parse_boq_pages(pages: list[Page]) -> BoqReading:
    """The items of a BOQ that came as lines of text (a PDF)."""
    items: list[BoqItem] = []
    unread: list[str] = []
    for group in boq_groups(pages):
        if group.tail or not group.columns:
            continue
        label = group.code or f"page {group.page}, line {group.line}"
        if not group.quantity_lines:
            if group.code and any(_TWO_NUMBERS.search(line) for line in group.lines):
                unread.append(label)
            continue
        item = _read_item(group)
        if item:
            items.append(item)
        else:
            unread.append(label)
    return BoqReading(items, unread)


def boq_pdf_pages(data: bytes) -> list[Page]:
    """A BOQ PDF's text, by reading order, or by position if that finds no rows."""
    pages = parse_pdf(data)
    if any(g.quantity_lines for g in boq_groups(pages)):
        return pages
    by_position = [
        Page(p.number, "\n".join(" ".join(line.split()) for line in p.text.splitlines()))
        for p in parse_pdf(data, layout=True)
    ]
    return by_position if any(g.quantity_lines for g in boq_groups(by_position)) else pages


def read_boq(data: bytes, filename: str) -> BoqReading:
    """The items of a BOQ file. Raises TableError when no BOQ table is found in it."""
    if PurePath(filename).suffix.lower() != ".pdf":
        return BoqReading(parse_boq(read_sheets(data, filename)), [])
    pages = boq_pdf_pages(data)
    if not any(p.text.strip() for p in pages):
        raise TableError("the PDF is a scan, with no text to read. Upload the Excel file.")
    reading = parse_boq_pages(pages)
    if not reading.items and not reading.unread:
        raise TableError("no table with description, unit and quantity columns was found.")
    return reading


@dataclass(frozen=True)
class _Row:
    description: str
    unit: str
    written: dict[str, str]  # quantity, rate, amount, as printed


def _read_row(group: BoqGroup) -> _Row | None:
    """Which number is which in a PDF item, or None unless it is certain."""
    if len(group.quantity_lines) != 1 or not group.columns:
        return None
    at = group.quantity_lines[0]
    match = _quantity_match(group.lines[at], group.columns)
    if match is None:
        return None
    numeric = [c for c in group.columns if c != "unit"]
    printed = match["nums"].split()
    if "qty" in match.groupdict():
        printed = [match["qty"], *printed]
    # All the columns, or the quantity alone. Two numbers under three headings
    # could be a rate or an amount, and choosing would be a guess.
    if len(printed) == len(numeric):
        written = dict(zip(numeric, printed, strict=True))
    elif len(printed) == 1 and numeric[0] == "quantity":
        written = {"quantity": printed[0]}
    else:
        return None
    quantity, rate, amount = (to_number(written.get(k, "")) for k in ("quantity", "rate", "amount"))
    if quantity is None or not _agrees(quantity, rate, amount):
        return None

    words = [*group.lines[:at], match["text"], *group.lines[at + 1 :]]
    description = " ".join(" ".join(words).split())
    if group.code:
        description = re.sub(rf"^{re.escape(group.code)}[.)]?\s+", "", description)
    return _Row(description, match["unit"], written) if description else None


def _read_item(group: BoqGroup) -> BoqItem | None:
    row = _read_row(group)
    if row is None:
        return None
    quantity, rate, amount = (
        to_number(row.written.get(k, "")) for k in ("quantity", "rate", "amount")
    )
    assert quantity is not None  # _read_row refuses a row without one
    return BoqItem(
        item_code=group.code or f"Page {group.page}!L{group.line}",
        description=row.description,
        unit=row.unit,
        quantity=quantity,
        rate_inr=rate,
        amount_inr=amount,
        sheet=f"Page {group.page}",
        row_number=group.line,
    )


def _agrees(quantity: Decimal, rate: Decimal | None, amount: Decimal | None) -> bool:
    """False when the three numbers contradict each other: a misread row, or an error
    in the BOQ. Either way a person should look. Nothing is corrected here."""
    if rate is None or amount is None:
        return True
    return abs(quantity * rate - amount) <= max(Decimal(1), abs(amount) * Decimal("0.005"))
