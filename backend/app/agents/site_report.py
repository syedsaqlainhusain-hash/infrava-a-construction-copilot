"""The Daily Site Report agent.

What it does with one message from site:

1. stores it in `site_updates`, so the report can always be traced back to it;
2. asks the model to turn it into structured items (never to do arithmetic);
3. records any material movement, which is what reconciliation will read;
4. rebuilds the whole day's report from every stored extraction;
5. hands the draft to the approval queue, because a report leaves the company.

Step 4 rebuilds rather than appends. Appending would make the report depend on
the order messages arrived in, and would leave yesterday's totals stale after
an edit; rebuilding from stored extractions means the same updates always
produce the same report.

The division of labour is rule 1. The model reads "18 mistri" and returns
`{"trade": "Mason", "count": 18}`. It never sees a total, never adds two
counts, and the one piece of prose it writes -- the summary -- is checked
number by number before anyone sees it.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.agents.prompts import REPORT_SUMMARY_PROMPT_V1, SITE_UPDATE_EXTRACT_PROMPT_V2
from app.db.session import tenant
from app.llm import LLMError, chat, chat_json
from app.tools.reports import Extraction, MergedReport, merge_extractions

log = logging.getLogger(__name__)

# Site time, not server time. A message sent at 11 pm in Pune belongs to that
# day's report; on a UTC server it would silently land on the next one.
SITE_TZ = ZoneInfo("Asia/Kolkata")

CHANNELS = {"whatsapp", "telegram", "web", "email"}
KINDS = {"text", "voice", "photo", "file"}

# Any run of digits, with optional decimals and thousands separators.
_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")

EXTRACTION_KEYS = set(Extraction.model_fields)


class SiteReportError(RuntimeError):
    """The update could not be turned into report data."""


def site_date(when: datetime | None = None) -> date:
    """The report date a timestamp belongs to, in site-local time."""
    moment = when or datetime.now(SITE_TZ)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=SITE_TZ)
    return moment.astimezone(SITE_TZ).date()


# ------------------------------------------------------------- extraction


def extract_update(
    text: str,
    *,
    sender: str = "site",
    when: str = "",
    activities: list[str] | None = None,
    chat_json_fn: Callable[..., dict] | None = None,
) -> Extraction:
    """Turn one update into structured items.

    Invalid JSON gets one retry, then the update is stored unextracted rather
    than guessed at -- a report that is missing an update is recoverable, a
    report containing invented quantities is not.
    """
    prompt = SITE_UPDATE_EXTRACT_PROMPT_V2.format(
        sender=sender,
        time=when,
        text=text,
        activities=", ".join(activities) if activities else "(none recorded yet)",
    )
    messages = [{"role": "user", "content": prompt}]
    ask = chat_json_fn or chat_json

    last: Exception | None = None
    for attempt in (1, 2):
        try:
            raw = ask("extractor", messages)
            # Every field of Extraction has a default, so an unrelated JSON
            # object would validate into a perfectly empty extraction and the
            # day would silently read as "nothing happened". Requiring at
            # least one known key turns that into a visible failure.
            if not isinstance(raw, dict) or not (set(raw) & EXTRACTION_KEYS):
                raise ValueError(
                    f"response has none of the expected keys: {sorted(EXTRACTION_KEYS)}"
                )
            return Extraction.model_validate(raw)
        except (ValidationError, ValueError, KeyError) as exc:
            last = exc
            log.warning("site update extraction attempt %s failed: %s", attempt, exc)

    raise SiteReportError(f"Could not read this update as report data: {last}")


# ------------------------------------------------------------- persistence


def record_update(
    company_id: UUID | str,
    project_id: UUID | str,
    *,
    text: str,
    sender_id: UUID | str | None = None,
    channel: str = "web",
    kind: str = "text",
    external_id: str | None = None,
    received_at: datetime | None = None,
) -> UUID | None:
    """Store one update. Returns None if `external_id` was already seen.

    `received_at` is when site sent it, not when this ran. A WhatsApp message
    carries its own timestamp and may arrive late; storing "now" instead would
    file it under the wrong day, and the day it belongs to is exactly what the
    report is built from.

    The dedupe matters for WhatsApp, which redelivers a message when it does
    not get an acknowledgement quickly enough. Counting the same 28 bags twice
    is exactly the kind of error nobody notices until the month-end figures
    are wrong.
    """
    if channel not in CHANNELS:
        raise SiteReportError(f"channel must be one of {sorted(CHANNELS)}")
    if kind not in KINDS:
        raise SiteReportError(f"kind must be one of {sorted(KINDS)}")

    with tenant(company_id) as conn, conn.cursor() as cur:
        if external_id:
            cur.execute("SELECT id FROM site_updates WHERE external_id = %s", (external_id,))
            if cur.fetchone():
                return None
        cur.execute(
            "INSERT INTO site_updates"
            " (company_id, project_id, sender_id, channel, kind, external_id, transcript,"
            "  received_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, coalesce(%s, now())) RETURNING id",
            (
                company_id,
                project_id,
                sender_id,
                channel,
                kind,
                external_id,
                text,
                received_at,
            ),
        )
        return cur.fetchone()["id"]


def store_extraction(company_id: UUID | str, update_id: UUID | str, extraction: Extraction) -> None:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE site_updates SET extracted = %s WHERE id = %s",
            (json.dumps(extraction.model_dump()), update_id),
        )


def record_movements(
    company_id: UUID | str,
    project_id: UUID | str,
    update_id: UUID | str,
    extraction: Extraction,
    on_date: date,
) -> int:
    """Write the update's material movements. Returns how many rows were written.

    These rows are what material reconciliation will read instead of today's
    hard-coded fixtures, which is why they are written here rather than left
    inside the report's JSON.
    """
    rows = [
        (
            company_id,
            project_id,
            m.movement,
            m.material,
            m.quantity,
            m.unit or "",
            m.challan_no or None,
            on_date,
            update_id,
        )
        for m in extraction.materials
    ]
    if not rows:
        return 0
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO material_movements"
            " (company_id, project_id, movement, material, quantity, unit,"
            "  challan_no, on_date, source_update_id)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            rows,
        )
    return len(rows)


def planned_quantities(
    company_id: UUID | str, project_id: UUID | str, on_date: date
) -> dict[str, float]:
    """The day's plan. An empty dict means nothing is compared, not that plan is zero."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT activity, quantity FROM plan_quantities WHERE project_id = %s AND on_date = %s",
            (project_id, on_date),
        )
        return {r["activity"]: float(r["quantity"]) for r in cur.fetchall()}


def day_extractions(
    company_id: UUID | str, project_id: UUID | str, on_date: date
) -> list[Extraction]:
    """Every stored extraction for a site-local day, oldest first.

    The day boundary is computed in SQL against the site timezone, so an
    update at 11 pm IST belongs to that day wherever the server runs.
    """
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, extracted FROM site_updates"
            " WHERE project_id = %s"
            "   AND (received_at AT TIME ZONE 'Asia/Kolkata')::date = %s"
            "   AND extracted IS NOT NULL"
            "   AND excluded_at IS NULL"
            " ORDER BY received_at",
            (project_id, on_date),
        )
        rows = cur.fetchall()

    out: list[Extraction] = []
    for r in rows:
        try:
            out.append(_with_sources(Extraction.model_validate(r["extracted"]), str(r["id"])))
        except ValidationError:
            # A row written by an older shape of this code should not take the
            # whole day's report down with it.
            log.warning("skipping unreadable extraction on update %s", r["id"])
    return out


def _with_sources(extraction: Extraction, update_id: str) -> Extraction:
    """Stamp every item with the update it came from.

    Done here, in code, rather than asked of the model: the blueprint requires
    that each number trace to a message, and a model that forgets the id would
    break the trace silently.
    """
    for group in (
        extraction.manpower,
        extraction.work_done,
        extraction.materials,
        extraction.equipment,
        extraction.issues,
    ):
        for item in group:
            if update_id not in item.source_ids:
                item.source_ids.append(update_id)
    return extraction


def known_activities(company_id: UUID | str, project_id: UUID | str, on_date: date) -> list[str]:
    """Activity names already in use today: the day's work plus the day's plan.

    Handed to the extractor so the same work reported twice comes back under
    one name. Without it "brickwork" and "cube brickwork" are two activities,
    the day's quantity is split between them and neither matches the plan.
    """
    names: list[str] = []
    seen: set[str] = set()
    for source in (
        planned_quantities(company_id, project_id, on_date),
        {
            w.activity: 0
            for e in day_extractions(company_id, project_id, on_date)
            for w in e.work_done
        },
        # Names the consumption norms know. Without them "Slab casting L7"
        # comes back with the level inside the name, matches no norm, and
        # the cement poured into it cannot be reconciled.
        _norm_activity_names(company_id, project_id),
    ):
        for name in source:
            key = name.strip().casefold()
            if key and key not in seen:
                seen.add(key)
                names.append(name.strip())
    return names


def _norm_activity_names(company_id: UUID | str, project_id: UUID | str) -> dict[str, int]:
    """Activity names and aliases from the project's and company's norms."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT activity, aliases FROM consumption_norms"
            " WHERE project_id = %s OR project_id IS NULL",
            (project_id,),
        )
        rows = cur.fetchall()
    out: dict[str, int] = {}
    for r in rows:
        for name in [r["activity"], *(r["aliases"] or [])]:
            out[name] = 0
    return out


def build_report(company_id: UUID | str, project_id: UUID | str, on_date: date) -> MergedReport:
    """Rebuild a day's report from everything stored for it."""
    return merge_extractions(
        day_extractions(company_id, project_id, on_date),
        planned=planned_quantities(company_id, project_id, on_date),
    )


def save_report(
    company_id: UUID | str, project_id: UUID | str, on_date: date, report: MergedReport
) -> UUID:
    """Upsert the day's draft. A decided report is never overwritten by a new message."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO daily_reports (company_id, project_id, report_date, data, status)"
            " VALUES (%s, %s, %s, %s, 'draft')"
            " ON CONFLICT (project_id, report_date) DO UPDATE"
            "   SET data = EXCLUDED.data, updated_at = now()"
            "   WHERE daily_reports.status IN ('draft', 'awaiting_approval')"
            " RETURNING id",
            (company_id, project_id, on_date, json.dumps(report.model_dump())),
        )
        row = cur.fetchone()
        if row:
            return row["id"]
        # The report for this day was already approved or sent; leave it alone.
        cur.execute(
            "SELECT id FROM daily_reports WHERE project_id = %s AND report_date = %s",
            (project_id, on_date),
        )
        return cur.fetchone()["id"]


# ---------------------------------------------------------------- summary


def _numbers_in(text: str) -> set[str]:
    """Every number in a piece of text, normalised for comparison."""
    out: set[str] = set()
    for raw in _NUMBER_RE.findall(text):
        cleaned = raw.replace(",", "")
        try:
            out.add(f"{float(cleaned):g}")
        except ValueError:
            continue
    return out


def _numbers_available(report: MergedReport) -> set[str]:
    """Every number the summary is allowed to use."""
    allowed: set[str] = set()

    def add(value: Any) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, int | float):
            allowed.add(f"{float(value):g}")
        elif isinstance(value, str):
            allowed.update(_numbers_in(value))
        elif isinstance(value, dict):
            for v in value.values():
                add(v)
        elif isinstance(value, list):
            for v in value:
                add(v)

    add(report.model_dump())
    # A date written as "14" or a year in the heading is not an invented
    # quantity, so the checker is not asked to police them.
    allowed.update(str(n) for n in range(1, 32))
    allowed.update(str(y) for y in range(2024, 2036))
    return allowed


def write_summary(
    report: MergedReport,
    *,
    project_name: str,
    on_date: date,
    chat_fn: Callable[..., str] | None = None,
) -> str:
    """Ask the model for prose, then verify every number in it.

    Returns "" when the summary cannot be trusted, which the caller renders
    without -- the factual report is built from the data regardless, so the
    only thing lost is a paragraph.
    """
    if report.update_count == 0:
        return ""

    prompt = REPORT_SUMMARY_PROMPT_V1.format(
        project_name=project_name,
        date=on_date.isoformat(),
        report_json=json.dumps(report.model_dump(), ensure_ascii=False),
    )
    try:
        text = (chat_fn or chat)("writer", [{"role": "user", "content": prompt}]).strip()
    except LLMError as exc:
        log.warning("report summary unavailable: %s", exc)
        return ""

    invented = _numbers_in(text) - _numbers_available(report)
    if invented:
        log.warning(
            "rejected report summary: numbers not in the computed data: %s",
            ", ".join(sorted(invented)),
        )
        return ""
    return text


# ----------------------------------------------------------------- render


def render_report(
    report: MergedReport, *, project_name: str, on_date: date, summary: str = ""
) -> str:
    """The draft a person reads before approving. Numbers come from `report`."""
    lines = [f"Daily progress report - {project_name} - {on_date.strftime('%d %b %Y')}"]
    if report.weather:
        lines.append(f"Weather: {report.weather}")
    if summary:
        lines += ["", summary]

    if report.work_done:
        lines += ["", "Work done"]
        for w in report.work_done:
            where = f" at {w.location}" if w.location else ""
            amount = f": {w.quantity:g} {w.unit}".rstrip() if w.quantity is not None else ""
            lines.append(f"  - {w.activity}{where}{amount}")

    if report.against_plan:
        lines += ["", "Against plan"]
        for p in report.against_plan:
            mark = "  BEHIND" if p.behind else ""
            lines.append(
                f"  - {p.activity}: {p.achieved:g} of {p.planned:g} {p.unit}".rstrip()
                + f" ({p.variance_pct:+.2f}%){mark}"
            )

    if report.manpower:
        lines += ["", f"Labour: {report.labour_total} total"]
        for m in report.manpower:
            who = f" ({m.contractor})" if m.contractor else ""
            lines.append(f"  - {m.trade}{who}: {m.count}")

    if report.materials:
        lines += ["", "Materials"]
        for mat in report.materials:
            challan = f", challan {mat.challan_no}" if mat.challan_no else ""
            lines.append(
                f"  - {mat.material} {mat.movement}: {mat.quantity:g} {mat.unit}".rstrip() + challan
            )

    if report.equipment:
        lines += ["", "Equipment"]
        for e in report.equipment:
            detail = ", ".join(
                p
                for p in (f"{e.count} nos" if e.count else "", f"{e.hours:g} h" if e.hours else "")
                if p
            )
            lines.append(f"  - {e.name}: {detail}" if detail else f"  - {e.name}")

    if report.issues:
        lines += ["", "Issues"]
        for i in report.issues:
            rfi = " [possible RFI]" if i.possible_rfi else ""
            lines.append(f"  - {i.description} (impact: {i.impact}){rfi}")

    if report.missing_info:
        lines += ["", "Information pending"]
        lines += [f"  - {m}" for m in report.missing_info]

    lines += ["", f"Built from {report.update_count} site update(s)."]
    return "\n".join(lines)


# ------------------------------------------------------------------ entry


def handle_site_update(
    company_id: UUID | str,
    project_id: UUID | str,
    *,
    text: str,
    project_name: str = "this project",
    sender_id: UUID | str | None = None,
    sender_name: str = "site",
    channel: str = "web",
    kind: str = "text",
    external_id: str | None = None,
    when: datetime | None = None,
    chat_json_fn: Callable[..., dict] | None = None,
    chat_fn: Callable[..., str] | None = None,
) -> tuple[str, date]:
    """Record one update and return the redrafted report, with its date."""
    on_date = site_date(when)

    update_id = record_update(
        company_id,
        project_id,
        text=text,
        sender_id=sender_id,
        channel=channel,
        kind=kind,
        external_id=external_id,
        received_at=when,
    )
    if update_id is None:
        # Already seen. Redraft from what is stored rather than count it twice.
        report = build_report(company_id, project_id, on_date)
        return render_report(report, project_name=project_name, on_date=on_date), on_date

    extraction = extract_update(
        text,
        sender=sender_name,
        when=on_date.isoformat(),
        activities=known_activities(company_id, project_id, on_date),
        chat_json_fn=chat_json_fn,
    )
    store_extraction(company_id, update_id, extraction)
    record_movements(company_id, project_id, update_id, extraction, on_date)

    report = build_report(company_id, project_id, on_date)
    save_report(company_id, project_id, on_date, report)
    summary = write_summary(report, project_name=project_name, on_date=on_date, chat_fn=chat_fn)
    return (
        render_report(report, project_name=project_name, on_date=on_date, summary=summary),
        on_date,
    )
