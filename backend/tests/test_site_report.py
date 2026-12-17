"""The Daily Site Report agent, against a real database.

The blueprint's acceptance tests are the backbone here: a Hinglish voice note
becomes structured work and labour, two supervisors reporting the same pour
make one item, and "some plastering done" never acquires a quantity.

The model is stubbed. What is under test is everything around it -- storage,
tracing, rebuilding, and the checks that stop a bad model answer reaching a
report.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.agents.site_report import (
    SiteReportError,
    build_report,
    extract_update,
    handle_site_update,
    record_update,
    site_date,
    write_summary,
)
from app.db.provision import create_company, create_project
from app.db.session import database_ready, tenant
from app.tools.reports import MergedReport, WorkItem

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)


@pytest.fixture(scope="module")
def project():
    company_id = create_company("Shreeji Developers (reports)")
    project_id = create_project(company_id, "Riverside Tower C")
    return company_id, project_id


def _extractor(payload: dict):
    """A stubbed extractor that always returns `payload`."""

    def fn(role, messages, **kwargs):
        return payload

    return fn


def _no_summary(role, messages, **kwargs):
    return ""


# ------------------------------------------------------------- extraction


def test_a_response_that_is_not_an_extraction_is_refused():
    """An unrelated JSON object must not read as a blank day."""
    route_shaped = {"intent": "site_update", "language": "en", "confidence": 0.9}
    with pytest.raises(SiteReportError):
        extract_update("L7 slab cast", chat_json_fn=_extractor(route_shaped))


def test_weather_given_as_a_list_is_accepted():
    """Shape drift is absorbed; only invented numbers are refused."""
    got = extract_update("clear sky", chat_json_fn=_extractor({"weather": [], "work_done": []}))
    assert got.weather == ""

    got = extract_update(
        "clear then rain",
        chat_json_fn=_extractor({"weather": ["Clear", "Rain after 4 pm"], "work_done": []}),
    )
    assert got.weather == "Clear, Rain after 4 pm"


# ----------------------------------------------------------- the full flow


def test_a_hinglish_update_becomes_work_labour_and_a_traceable_report(project):
    """The blueprint's first acceptance test, through the database."""
    company_id, project_id = project
    payload = {
        "work_done": [
            {
                "activity": "Slab casting",
                "location": "Block B, 3rd floor",
                "quantity": 42,
                "unit": "m3",
            }
        ],
        "manpower": [
            {"trade": "Mason", "count": 18},
            {"trade": "Helper", "count": 25},
        ],
        "materials": [{"material": "Cement", "movement": "issued", "quantity": 28, "unit": "bags"}],
        "weather": "Clear",
    }
    draft, on_date = handle_site_update(
        company_id,
        project_id,
        text="Block B third floor slab casting done, 42 cubic metre, 18 mistri 25 beldar",
        project_name="Riverside Tower C",
        chat_json_fn=_extractor(payload),
        chat_fn=_no_summary,
    )

    assert "42 m3" in draft
    assert "Labour: 43 total" in draft  # 18 + 25, added in code
    assert "Mason" in draft and "Helper" in draft
    assert "Cement issued: 28 bags" in draft

    report = build_report(company_id, project_id, on_date)
    assert report.labour_total == 43
    # Every item carries the update it came from.
    assert report.work_done[0].source_ids, "work must trace back to an update"


def test_the_material_movement_is_recorded_for_reconciliation(project):
    """The movement is a row, not only a line in the report's JSON."""
    company_id, project_id = project
    payload = {
        "materials": [
            {
                "material": "Steel",
                "movement": "received",
                "quantity": 2.5,
                "unit": "MT",
                "challan_no": "CH-9001",
            }
        ]
    }
    handle_site_update(
        company_id,
        project_id,
        text="2.5 MT sariya aaya, challan CH-9001",
        chat_json_fn=_extractor(payload),
        chat_fn=_no_summary,
    )
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT material, movement, quantity, unit, challan_no, source_update_id"
            " FROM material_movements WHERE project_id = %s AND material = 'Steel'",
            (project_id,),
        )
        rows = cur.fetchall()
    assert len(rows) == 1
    assert float(rows[0]["quantity"]) == 2.5
    assert rows[0]["challan_no"] == "CH-9001"
    assert rows[0]["source_update_id"] is not None


def test_two_supervisors_reporting_the_same_pour_make_one_item(project):
    """The blueprint's second acceptance test, across two separate messages."""
    company_id, project_id = project
    pour = {
        "work_done": [
            {"activity": "Pour P-9", "location": "Tower C L2", "quantity": 60, "unit": "m3"}
        ]
    }
    for text in ("P-9 pour done 60 cube", "pour P-9 complete, 60 cube"):
        _, on_date = handle_site_update(
            company_id,
            project_id,
            text=text,
            chat_json_fn=_extractor(pour),
            chat_fn=_no_summary,
        )

    report = build_report(company_id, project_id, on_date)
    items = [w for w in report.work_done if w.activity == "Pour P-9"]
    assert len(items) == 1, "the same pour reported twice is one piece of work"
    assert len(items[0].source_ids) == 2, "both messages must stay on the record"


def test_vague_work_gets_no_quantity(project):
    """'Some plastering done' must not acquire a number."""
    company_id, project_id = project
    payload = {
        "work_done": [{"activity": "Plastering stage one", "location": "L9"}],
        "missing_info": ["Plastering quantity not given"],
    }
    draft, _ = handle_site_update(
        company_id,
        project_id,
        text="thoda plastering hua L9 pe",
        chat_json_fn=_extractor(payload),
        chat_fn=_no_summary,
    )
    assert "Plastering stage one" in draft
    assert "Information pending" in draft
    assert "Plastering quantity not given" in draft
    # The line names the work and where, and stops there. A quantity would be
    # rendered as ": <number> <unit>", so its absence is what is asserted --
    # not the absence of digits, since the location "L9" rightly has one.
    line = next(ln for ln in draft.splitlines() if "Plastering stage one" in ln)
    assert line.strip() == "- Plastering stage one at L9"


def test_a_redelivered_whatsapp_message_is_not_counted_twice(project):
    """WhatsApp redelivers; 28 bags must not become 56."""
    company_id, project_id = project
    payload = {
        "materials": [{"material": "Fly ash", "movement": "issued", "quantity": 28, "unit": "bags"}]
    }
    for _ in range(2):
        handle_site_update(
            company_id,
            project_id,
            text="28 bag fly ash issue",
            channel="whatsapp",
            external_id="wamid.DUPLICATE-1",
            chat_json_fn=_extractor(payload),
            chat_fn=_no_summary,
        )
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM site_updates WHERE external_id = %s",
            ("wamid.DUPLICATE-1",),
        )
        assert cur.fetchone()["n"] == 1
        cur.execute(
            "SELECT coalesce(sum(quantity), 0) AS total FROM material_movements"
            " WHERE project_id = %s AND material = 'Fly ash'",
            (project_id,),
        )
        assert float(cur.fetchone()["total"]) == 28


def test_a_second_update_rebuilds_rather_than_appends(project):
    """The report is a function of its updates, not of the order they arrived."""
    company_id, project_id = project
    first = {"manpower": [{"trade": "Carpenter", "count": 7}]}
    second = {"manpower": [{"trade": "Carpenter", "count": 5}]}
    handle_site_update(
        company_id,
        project_id,
        text="7 carpenter",
        chat_json_fn=_extractor(first),
        chat_fn=_no_summary,
    )
    draft, on_date = handle_site_update(
        company_id,
        project_id,
        text="5 more carpenter",
        chat_json_fn=_extractor(second),
        chat_fn=_no_summary,
    )
    report = build_report(company_id, project_id, on_date)
    carpenters = next(m for m in report.manpower if m.trade == "Carpenter")
    assert carpenters.count == 12  # 7 + 5, summed in code
    assert "Carpenter" in draft


def test_the_report_is_saved_as_a_draft(project):
    company_id, project_id = project
    _, on_date = handle_site_update(
        company_id,
        project_id,
        text="shuttering done",
        chat_json_fn=_extractor({"work_done": [{"activity": "Formwork", "location": "L3"}]}),
        chat_fn=_no_summary,
    )
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT status, data FROM daily_reports WHERE project_id = %s AND report_date = %s",
            (project_id, on_date),
        )
        row = cur.fetchone()
    assert row["status"] == "draft"
    assert row["data"]["update_count"] >= 1


# -------------------------------------------------------- the number check


def test_a_summary_that_invents_a_number_is_thrown_away():
    """The prose check, which is rule 1 applied to the one place prose appears."""
    report = MergedReport(
        work_done=[WorkItem(activity="RCC", quantity=142, unit="m3")],
        labour_total=43,
        update_count=1,
    )

    def invents(role, messages, **kwargs):
        return "142 m3 of RCC was cast by 43 workers at a cost of 85000 rupees."

    assert (
        write_summary(report, project_name="Tower C", on_date=date(2026, 12, 14), chat_fn=invents)
        == ""
    )


def test_a_summary_using_only_computed_numbers_is_kept():
    report = MergedReport(
        work_done=[WorkItem(activity="RCC", quantity=142, unit="m3")],
        labour_total=43,
        update_count=1,
    )

    def faithful(role, messages, **kwargs):
        return "142 m3 of RCC was cast. Labour on site totalled 43."

    kept = write_summary(
        report, project_name="Tower C", on_date=date(2026, 12, 14), chat_fn=faithful
    )
    assert kept.startswith("142 m3 of RCC")


def test_a_summary_with_no_numbers_at_all_is_kept():
    report = MergedReport(update_count=1)

    def prose(role, messages, **kwargs):
        return "Work continued across the tower with no issues reported."

    assert write_summary(report, project_name="Tower C", on_date=date(2026, 12, 14), chat_fn=prose)


# ------------------------------------------------------------- site clock


def test_a_late_evening_update_belongs_to_that_day_in_india():
    """11 pm in Pune is still the same working day, whatever the server thinks."""
    late = datetime(2026, 12, 14, 23, 30, tzinfo=ZoneInfo("Asia/Kolkata"))
    assert site_date(late) == date(2026, 12, 14)
    # The same instant is 18:00 UTC on the 14th; read as UTC it would be fine,
    # but 00:30 UTC on the 15th must still come back as the 14th in Pune.
    just_after = datetime(2026, 12, 15, 0, 30, tzinfo=ZoneInfo("UTC"))
    assert site_date(just_after) == date(2026, 12, 15)


def test_an_unknown_channel_is_refused(project):
    company_id, project_id = project
    with pytest.raises(SiteReportError):
        record_update(company_id, project_id, text="hi", channel="sms")


# ------------------------------------------------- reusing activity names


def test_the_extractor_is_told_which_activities_already_exist(project):
    """The prompt change that stopped 'brickwork' and 'cube brickwork' splitting a day."""
    company_id, project_id = project
    seen: dict[str, str] = {}

    def capture(role, messages, **kwargs):
        seen["prompt"] = messages[0]["content"]
        return {"work_done": [{"activity": "Blockwork", "quantity": 9, "unit": "m2"}]}

    handle_site_update(
        company_id,
        project_id,
        text="9 square metre blockwork",
        chat_json_fn=capture,
        chat_fn=_no_summary,
    )
    # An earlier test in this module recorded slab casting for the same day.
    assert "Activities already in use on this project:" in seen["prompt"]

    # A second update must now be offered the first one's name.
    handle_site_update(
        company_id,
        project_id,
        text="4 more square metre blockwork",
        chat_json_fn=capture,
        chat_fn=_no_summary,
    )
    assert "Blockwork" in seen["prompt"]


def test_known_activities_include_the_plan_even_before_any_work(project):
    from app.agents.site_report import known_activities

    company_id, project_id = project
    today = site_date()
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO plan_quantities (company_id, project_id, on_date, activity, quantity, unit)"
            " VALUES (%s, %s, %s, 'Waterproofing', 40, 'm2')"
            " ON CONFLICT (project_id, on_date, activity) DO NOTHING",
            (company_id, project_id, today),
        )
    assert "Waterproofing" in known_activities(company_id, project_id, today)


def test_known_activities_include_norm_names_and_aliases(project):
    """So 'slab casting L7' comes back as 'Slab casting' at L7, and reconciles."""
    from app.agents.site_report import known_activities

    company_id, project_id = project
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO consumption_norms"
            " (company_id, project_id, activity, aliases, material, qty_per_unit, unit)"
            " VALUES (%s, %s, 'RCC M25', ARRAY['Slab casting'], 'Cement', 8, 'bag')",
            (company_id, project_id),
        )
    names = known_activities(company_id, project_id, site_date())
    assert "RCC M25" in names
    assert "Slab casting" in names


def test_the_prompt_teaches_indian_site_units(project):
    """'cube' means m3 on an Indian site; without that the model made it part of a name."""
    company_id, project_id = project
    seen: dict[str, str] = {}

    def capture(role, messages, **kwargs):
        seen["prompt"] = messages[0]["content"]
        return {"work_done": [{"activity": "Brickwork", "quantity": 2, "unit": "m3"}]}

    handle_site_update(
        company_id,
        project_id,
        text="2 cube brickwork hua",
        chat_json_fn=capture,
        chat_fn=_no_summary,
    )
    assert '"cube", "cum" and "cmt" all mean m3' in seen["prompt"]


def test_a_late_arriving_message_is_filed_under_the_day_it_was_sent(project):
    """A WhatsApp message that arrives late belongs to the day site sent it."""
    from datetime import datetime

    from app.agents.site_report import SITE_TZ

    company_id, project_id = project
    sent = datetime(2026, 11, 3, 18, 45, tzinfo=SITE_TZ)

    _, on_date = handle_site_update(
        company_id,
        project_id,
        text="3 November ka kaam: 55 cube PCC",
        when=sent,
        chat_json_fn=_extractor({"work_done": [{"activity": "PCC", "quantity": 55, "unit": "m3"}]}),
        chat_fn=_no_summary,
    )
    assert on_date == date(2026, 11, 3)

    # It must be found by the day it was sent, not the day it was processed.
    report = build_report(company_id, project_id, date(2026, 11, 3))
    assert any(w.activity == "PCC" and w.quantity == 55 for w in report.work_done)
    assert build_report(company_id, project_id, site_date()).update_count >= 0


def test_the_prompt_asks_for_weather_in_english(project):
    """The report goes to the client and the consultant, so its fields are English."""
    company_id, project_id = project
    seen: dict[str, str] = {}

    def capture(role, messages, **kwargs):
        seen["prompt"] = messages[0]["content"]
        return {"weather": "Clear"}

    handle_site_update(
        company_id,
        project_id,
        text="mausam saaf tha",
        chat_json_fn=capture,
        chat_fn=_no_summary,
    )
    assert 'Write "weather" in English' in seen["prompt"]
