"""Pilot requests in an Excel file, kept up to date as they arrive.

The database is the record; the workbook is a copy for the person who works
in Excel (PILOT_REQUESTS_XLSX). It is updated in place, not rewritten: a
request is found by its id, so columns and notes added by hand stay, and so
does the order of rows.

While the file is open in Excel, Windows will not let anyone else write it.
Nothing is lost: the requests are in the database, and the copy is retried
until the file is closed.

What strangers typed into a public form goes into cells as text, always. A
company called "=HYPERLINK(...)" must not become a working formula.
"""

from __future__ import annotations

import io
import logging
import os
import threading
import time
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell import Cell
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

from app.agents.site_report import SITE_TZ
from app.config import get_settings

log = logging.getLogger(__name__)

SHEET = "Pilot requests"
ID_COLUMN = "Request ID"
COLUMNS = {
    "Received": 18,
    "Status": 11,
    "Company": 28,
    "Name": 22,
    "Role": 20,
    "Email": 30,
    "Mobile": 16,
    "Project": 34,
    "Location": 18,
    "Decided": 18,
    ID_COLUMN: 38,
}
RETRY_SECONDS = 15
GIVE_UP_AFTER = 12 * 60 * 60


def _time(value) -> str:
    return value.astimezone(SITE_TZ).strftime("%d %b %Y, %H:%M") if value else ""


def _values(r: dict) -> dict[str, str]:
    return {
        "Received": _time(r["created_at"]),
        "Status": r["status"].capitalize(),
        "Company": r["company_name"],
        "Name": r["contact_name"],
        "Role": r["contact_role"],
        "Email": r["email"],
        "Mobile": r["phone"],
        "Project": r["project_name"],
        "Location": r["location"],
        "Decided": _time(r["decided_at"]),
        ID_COLUMN: str(r["id"]),
    }


def _put(cell: Cell, text: str) -> None:
    cell.value = text or None
    if text:
        cell.data_type = "s"  # never a formula, whatever it starts with


def _new_sheet() -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    for i, (name, width) in enumerate(COLUMNS.items(), start=1):
        ws.cell(1, i, name).font = Font(bold=True)
        ws.column_dimensions[ws.cell(1, i).column_letter].width = width
    ws.freeze_panes = "A2"
    return wb


def _merge(ws: Worksheet, requests: list[dict]) -> None:
    """Update rows already there, append the rest. Other columns are not touched."""
    where = {str(c.value).strip(): c.column for c in ws[1] if c.value is not None}
    if ID_COLUMN not in where:
        raise ValueError(f"the sheet has no '{ID_COLUMN}' column")
    rows = {
        str(ws.cell(r, where[ID_COLUMN]).value): r
        for r in range(2, ws.max_row + 1)
        if ws.cell(r, where[ID_COLUMN]).value
    }
    last = max(rows.values(), default=1)
    for request in sorted(requests, key=lambda r: r["created_at"]):
        values = _values(request)
        row = rows.get(values[ID_COLUMN])
        if row is None:
            last += 1
            while any(c.value is not None for c in ws[last]):
                last += 1  # something written by hand below the table
            row = last
        for name, text in values.items():
            if name in where:
                _put(ws.cell(row, where[name]), text)


def workbook_bytes(requests: list[dict]) -> bytes:
    """A fresh workbook of every request, to download."""
    wb = _new_sheet()
    _merge(wb.active, requests)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def write_workbook(path: Path, requests: list[dict]) -> None:
    """Bring the file at `path` up to date. Raises PermissionError while it is open."""
    wb = load_workbook(path) if path.exists() else _new_sheet()
    _merge(wb[SHEET] if SHEET in wb.sheetnames else wb.active, requests)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Written beside it and swapped in, so a crash cannot leave half a file.
    draft = path.with_name(f".{path.stem}.tmp.xlsx")
    try:
        wb.save(draft)
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)


_lock = threading.Lock()
_running = False
_again = False


def sync_soon() -> None:
    """Copy the requests into the workbook in the background. Does nothing if it is off."""
    global _running, _again
    if not get_settings().pilot_requests_xlsx:
        return
    with _lock:
        _again = True
        if _running:
            return
        _running = True
    threading.Thread(target=_sync, name="pilot-sheet", daemon=True).start()


def _sync() -> None:
    global _running, _again
    from app.pilots import list_requests

    deadline = time.monotonic() + GIVE_UP_AFTER
    warned = False
    while True:
        with _lock:
            _again = False
        try:
            write_workbook(Path(get_settings().pilot_requests_xlsx), list_requests())
        except PermissionError:
            if not warned:
                log.warning("the pilot requests workbook is open; it will be updated once closed")
                warned = True
            if time.monotonic() < deadline:
                time.sleep(RETRY_SECONDS)
                continue
        except Exception:
            log.exception("pilot requests workbook not updated; the requests are in the database")
        with _lock:
            if not _again:
                _running = False
                return
