"""Read spreadsheets into rows, and pick columns out of them by header.

QS teams keep BOQs, norms and plans in Excel. These helpers turn an .xlsx or
.csv into plain rows, and find the column that holds "quantity" whatever the
sheet calls it ("Qty", "Quantity", "QTY."). Values are kept as the text of
the cell; numbers are parsed with `to_number`, which accepts what is written
and rejects what is not, rather than coercing it (rule 1: numbers are copied,
never invented).
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path


class TableError(ValueError):
    """The file cannot be read as a table, or a required column is missing."""


@dataclass(frozen=True)
class Sheet:
    name: str
    rows: list[list[str]]  # every cell as text; row index 0 is spreadsheet row 1


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def read_sheets(data: bytes, filename: str) -> list[Sheet]:
    suffix = Path(filename).suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # any parse failure is the same answer
            raise TableError(f"Could not open the spreadsheet: {exc}") from exc
        sheets = [
            Sheet(
                ws.title, [[_cell_text(c) for c in row] for row in ws.iter_rows(values_only=True)]
            )
            for ws in wb.worksheets
        ]
        wb.close()
        return sheets
    if suffix in {".csv", ".txt"}:
        text = data.decode("utf-8-sig", errors="replace")
        return [
            Sheet(
                Path(filename).stem, [[c.strip() for c in r] for r in csv.reader(io.StringIO(text))]
            )
        ]
    raise TableError("Upload an .xlsx or .csv file.")


def header_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def find_columns(header: list[str], wanted: dict[str, set[str]]) -> dict[str, int]:
    """Map logical names to column indexes, by header synonyms. First match wins."""
    keys = [header_key(h) for h in header]
    found: dict[str, int] = {}
    for logical, synonyms in wanted.items():
        for i, k in enumerate(keys):
            if k in synonyms and i not in found.values():
                found[logical] = i
                break
    return found


def to_number(text: str) -> Decimal | None:
    """The number written in a cell, or None. '1,250.50' -> 1250.50; '12 bags' -> None."""
    cleaned = text.strip().replace(",", "").replace("₹", "").strip()
    if not cleaned:
        return None
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def to_date(text: str) -> date | None:
    text = text.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def records(
    sheet: Sheet, wanted: dict[str, set[str]], required: set[str], scan_rows: int = 30
) -> tuple[list[dict[str, str]], dict[str, int], int]:
    """Rows under the first header row that has every required column.

    Returns (records, column map, header row index). Each record maps logical
    names to cell text and carries `_row`, the 1-based spreadsheet row.
    """
    for h, header in enumerate(sheet.rows[:scan_rows]):
        cols = find_columns(header, wanted)
        if required <= set(cols):
            out = []
            for r, row in enumerate(sheet.rows[h + 1 :], start=h + 2):
                rec = {name: (row[i] if i < len(row) else "") for name, i in cols.items()}
                if any(v for v in rec.values()):
                    rec["_row"] = str(r)
                    out.append(rec)
            return out, cols, h
    raise TableError(
        f"Sheet '{sheet.name}': no header row with columns for {', '.join(sorted(required))}."
    )
