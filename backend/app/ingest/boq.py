"""BOQ spreadsheets -> boq_items rows. No model involved.

A BOQ is already a table: item number, description, unit, quantity, rate,
amount. The only judgement is which row is the header and which rows are
items, and both are decided by rules a QS can check:

* the header is the first row (in the first 30) with a description, a unit
  and a quantity column;
* an item is a row whose quantity cell is a number and whose description is
  not empty. Section headings ("SUBSTRUCTURE"), sub-totals without a unit and
  notes are skipped, not guessed into items.

Quantities, rates and amounts are copied as written in the cell (Decimal, not
float). The amount is never computed: if the sheet has no amount column, the
amount is left empty rather than multiplied out here.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.ingest.tables import Sheet, TableError, records, to_number

BOQ_COLUMNS = {
    "item_code": {
        "item",
        "item no",
        "item code",
        "s no",
        "sl no",
        "sr no",
        "sno",
        "code",
        "boq item",
        "item number",
        "ref",
        "boq ref",
    },
    "description": {
        "description",
        "item description",
        "description of item",
        "particulars",
        "description of work",
        "work description",
    },
    "unit": {"unit", "units", "uom", "unit of measurement"},
    "quantity": {"qty", "quantity", "boq qty", "boq quantity", "qty boq", "total qty"},
    "rate": {"rate", "rate inr", "rate rs", "unit rate", "rate in rs", "rate rupees"},
    "amount": {"amount", "amount inr", "amount rs", "total amount", "amount in rs", "total"},
}


@dataclass(frozen=True)
class BoqItem:
    item_code: str
    description: str
    unit: str
    quantity: Decimal
    rate_inr: Decimal | None
    amount_inr: Decimal | None
    sheet: str
    row_number: int


def parse_boq(sheets: list[Sheet]) -> list[BoqItem]:
    """Every item row from every sheet that has a BOQ header."""
    items: list[BoqItem] = []
    errors: list[str] = []
    for sheet in sheets:
        try:
            rows, _, _ = records(sheet, BOQ_COLUMNS, {"description", "unit", "quantity"})
        except TableError as exc:
            errors.append(str(exc))
            continue
        for rec in rows:
            qty = to_number(rec.get("quantity", ""))
            description = rec.get("description", "").strip()
            unit = rec.get("unit", "").strip()
            if qty is None or not description or not unit:
                continue
            row = int(rec["_row"])
            items.append(
                BoqItem(
                    item_code=rec.get("item_code", "").strip() or f"{sheet.name}!R{row}",
                    description=description,
                    unit=unit,
                    quantity=qty,
                    rate_inr=to_number(rec.get("rate", "")),
                    amount_inr=to_number(rec.get("amount", "")),
                    sheet=sheet.name,
                    row_number=row,
                )
            )
    if not items and errors:
        raise TableError(" ".join(errors))
    return items
