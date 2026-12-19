"""A conversation with someone on site, on WhatsApp or Telegram.

The channel works out who is writing (their phone number, or a linked Telegram
account) and hands the message here. In order:

1. **Once.** The message id is written to `inbound_messages` first; a
   redelivery finds it there and stops.
2. **Commands, in code.** "project", "approvals", "approve 1", "reject 1
   reason", "pdf", "reminders off", "help". These are exact words, handled without a model, because
   switching projects or approving a report must not depend on a guess.
3. **Which project.** The person's chosen project, or their only one. With
   several and none chosen, they are asked -- never guessed for them.
4. **Content.** Voice notes are transcribed (Whisper via app/llm.py). Photos
   are stored against the day's site record. Text and transcripts go to the
   same LangGraph workflow the web app uses.
5. **Reply**, and record it.

Everything runs inside the company the channel's directory lookup returned,
never one named in the message.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from app.config import get_settings
from app.db.session import tenant
from app.integrations.message import Inbound

log = logging.getLogger(__name__)

HELP = (
    "What you can do here:\n"
    "- Ask about drawings, specs or the BOQ\n"
    "- Send site progress, labour or material as text or a voice note\n"
    "- Send photos of work or delivery challans\n"
    "- 'project' to see or change your project\n"
    "- 'approvals' to see what is waiting for you; 'approve 1' or 'reject 1 reason'\n"
    "- 'pdf' to get the latest daily report as a PDF\n"
    "- 'reminders off' to stop reminders, 'reminders on' to start them"
)

_PROJECT_CMD = re.compile(r"^\s*(?:project|projects)\b\s*(.*)$", re.IGNORECASE | re.DOTALL)
_APPROVALS_CMD = re.compile(r"^\s*(?:approvals|pending)\s*$", re.IGNORECASE)
_DECIDE_CMD = re.compile(r"^\s*(approve|reject)\s+(\d+)\b\s*(.*)$", re.IGNORECASE | re.DOTALL)
_PDF_CMD = re.compile(r"^\s*(?:pdf|report pdf)\s*$", re.IGNORECASE)
_REMINDERS_CMD = re.compile(r"^\s*reminders?\s*(on|off)?\s*$", re.IGNORECASE)
_HELP_CMD = re.compile(r"^\s*(?:help|menu|\?)\s*$", re.IGNORECASE)

MEDIA_SUFFIX = {
    "audio/ogg": ".ogg",
    "audio/ogg; codecs=opus": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
    "audio/amr": ".amr",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}


@dataclass
class Services:
    """The outside world, injectable so the flow is tested without a network."""

    send: Callable[..., object]
    download: Callable[[str], tuple[bytes, str]]
    transcribe: Callable[..., str]
    graph: object | None = None
    graph_config: dict | None = None
    channel: str = "whatsapp"
    # True when `send` accepts `options=[[(label, data)]]` and shows buttons.
    buttons: bool = False
    # (chat, file name, bytes, caption). None where the app cannot send files.
    send_document: Callable[..., object] | None = None


# ----------------------------------------------------------------- records


def _claim(company_id: UUID, user_id: UUID, msg: Inbound, channel: str) -> UUID | None:
    """Record the message; None if it was already received (a redelivery)."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO inbound_messages"
            " (company_id, user_id, channel, external_id, kind, body, received_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (external_id) DO NOTHING RETURNING id",
            (company_id, user_id, channel, msg.message_id, msg.kind, msg.text, msg.sent_at),
        )
        row = cur.fetchone()
    return row["id"] if row else None


def _finish(
    company_id: UUID,
    row_id: UUID,
    *,
    reply: str,
    status: str = "answered",
    intent: str | None = None,
    project_id: UUID | None = None,
    body: str | None = None,
    file_url: str | None = None,
) -> None:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE inbound_messages SET reply = %s, status = %s, intent = coalesce(%s, intent),"
            " project_id = coalesce(%s, project_id), body = coalesce(%s, body),"
            " file_url = coalesce(%s, file_url) WHERE id = %s",
            (reply, status, intent, project_id, body, file_url, row_id),
        )


def _user(company_id: UUID, user_id: UUID) -> dict:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, name, is_admin, active_project_id FROM users WHERE id = %s", (user_id,)
        )
        return cur.fetchone() or {}


def _projects(company_id: UUID, user: dict) -> list[dict]:
    """Projects this person can act on: their memberships, or all for an admin."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        if user.get("is_admin"):
            cur.execute(
                "SELECT p.id, p.name, coalesce(m.role, 'admin') AS role FROM projects p"
                " LEFT JOIN project_members m ON m.project_id = p.id AND m.user_id = %s"
                " ORDER BY p.name",
                (user["id"],),
            )
        else:
            cur.execute(
                "SELECT p.id, p.name, m.role FROM projects p"
                " JOIN project_members m ON m.project_id = p.id"
                " WHERE m.user_id = %s ORDER BY p.name",
                (user["id"],),
            )
        return cur.fetchall()


def _set_active(company_id: UUID, user_id: UUID, project_id: UUID) -> None:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET active_project_id = %s WHERE id = %s", (project_id, user_id))


def _store_media(
    company_id: UUID, project_id: UUID, channel: str, message_id: str, data: bytes, mime: str
) -> str:
    suffix = MEDIA_SUFFIX.get((mime or "").lower(), ".bin")
    safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", message_id)[:120]
    relative = Path(str(company_id)) / str(project_id) / channel / f"{safe_id}{suffix}"
    absolute = Path(get_settings().storage_dir) / relative
    absolute.parent.mkdir(parents=True, exist_ok=True)
    absolute.write_bytes(data)
    return relative.as_posix()


def _attach_file(company_id: UUID, external_id: str, file_url: str | None) -> None:
    if not file_url:
        return
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE site_updates SET file_url = %s WHERE external_id = %s", (file_url, external_id)
        )


# ---------------------------------------------------------------- commands


def _project_list(projects: list[dict], active: UUID | None) -> str:
    lines = ["Your projects:"]
    for i, p in enumerate(projects, start=1):
        mark = "  <- current" if active and p["id"] == active else ""
        lines.append(f"{i}. {p['name']}{mark}")
    lines.append("Reply 'project 2' (the number) to switch.")
    return "\n".join(lines)


def _choose_project(arg: str, projects: list[dict]) -> dict | None:
    arg = arg.strip()
    if arg.isdigit():
        i = int(arg)
        return projects[i - 1] if 1 <= i <= len(projects) else None
    matches = [p for p in projects if p["name"].casefold() == arg.casefold()]
    return matches[0] if len(matches) == 1 else None


def _decidable(company_id: UUID, user: dict, project_id: UUID) -> list:
    from app.approvals import list_approvals
    from app.permissions import approvers_for, can

    return [
        a
        for a in list_approvals(company_id, status="pending", project_id=project_id)
        if can(company_id, user["id"], project_id, approvers_for(a.item_type))
    ]


def _approvals_text(pending: list) -> str:
    if not pending:
        return "Nothing is waiting for your approval on this project."
    lines = ["Waiting for you:"]
    for i, a in enumerate(pending, start=1):
        # The text itself, not just its title: nobody should approve a report
        # they have not been shown.
        lines += [f"{i}. {a.title}", a.detail, ""]
    lines.append("Reply 'approve 1', or 'reject 1' and what needs fixing.")
    return "\n".join(lines)


def _reminders(company_id: UUID, user_id: UUID, choice: str | None) -> str:
    with tenant(company_id) as conn, conn.cursor() as cur:
        if choice:
            cur.execute(
                "UPDATE users SET reminders = %s WHERE id = %s", (choice.lower() == "on", user_id)
            )
        cur.execute("SELECT reminders FROM users WHERE id = %s", (user_id,))
        on = cur.fetchone()["reminders"]
    if on:
        return "Reminders are on. Send 'reminders off' to stop them."
    return "Reminders are off. Send 'reminders on' to start them."


def _latest_pdf(company_id: UUID, project_id: UUID) -> tuple[str, bytes] | None:
    from app.delivery import report_pdf

    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT max(report_date) AS day FROM daily_reports WHERE project_id = %s", (project_id,)
        )
        day = cur.fetchone()["day"]
    return report_pdf(company_id, project_id, day) if day else None


# ----------------------------------------------------------------- buttons


def _project_buttons(projects: list[dict]) -> list:
    return [[(p["name"][:60], f"project:{p['id']}")] for p in projects[:50]]


def approval_buttons(approval) -> list:
    return [[("Approve", f"approve:{approval.id}"), ("Send back", f"reject:{approval.id}")]]


def select_project(company_id: UUID, user_id: UUID, project_id: UUID) -> str:
    """Switch project from a button. Only to one this person is on."""
    projects = _projects(company_id, _user(company_id, user_id))
    chosen = next((p for p in projects if p["id"] == project_id), None)
    if chosen is None:
        return "You are no longer on that project."
    _set_active(company_id, user_id, project_id)
    return f"Now working on {chosen['name']}."


def decide_by_id(
    company_id: UUID,
    user_id: UUID,
    approval_id: UUID,
    *,
    approved: bool,
    comment: str | None = None,
) -> str:
    """Decide an approval, after checking this person may, right now."""
    from app.approvals import ApprovalError, decide, get_approval
    from app.permissions import approvers_for, can

    approval = get_approval(company_id, approval_id)
    if approval is None:
        return "I could not find that approval."
    if not can(company_id, user_id, approval.project_id, approvers_for(approval.item_type)):
        return "You are not allowed to decide this."
    try:
        decided = decide(
            company_id, approval_id, decided_by=user_id, approved=approved, comment=comment
        )
    except ApprovalError as exc:
        return str(exc)
    return f"{'Approved' if approved else 'Sent back'}: {decided.title}."


# -------------------------------------------------------------------- main


def handle_message(msg: Inbound, company_id: UUID, user_id: UUID, services: Services) -> str | None:
    """Process one message from a known person and reply. Returns the reply, if any."""
    row_id = _claim(company_id, user_id, msg, services.channel)
    if row_id is None:
        return None  # a redelivery of a message already handled

    def reply(text: str, *, options: list | None = None, **kw) -> str:
        extra = {"options": options} if options and services.buttons else {}
        try:
            services.send(msg.sender, text, reply_to=msg.message_id, **extra)
        except Exception as exc:  # noqa: BLE001 - record the failure, keep the message
            log.warning("%s reply failed: %s", services.channel, exc)
            kw["status"] = "failed"
        _finish(company_id, row_id, reply=text, **kw)
        return text

    user = _user(company_id, user_id)
    projects = _projects(company_id, user)
    text = msg.text.strip()

    if msg.kind == "text" and _HELP_CMD.match(text):
        return reply(HELP, intent="help")

    if msg.kind == "text" and (m := _REMINDERS_CMD.match(text)):
        return reply(_reminders(company_id, user_id, m.group(1)), intent="reminders")

    if msg.kind == "text" and (m := _PROJECT_CMD.match(text)):
        if not projects:
            return reply("You are not on any project yet. Ask your admin to add you.")
        arg = m.group(1).strip()
        if not arg:
            return reply(
                _project_list(projects, user.get("active_project_id")),
                intent="project",
                options=_project_buttons(projects),
            )
        chosen = _choose_project(arg, projects)
        if chosen is None:
            return reply(
                "I could not find that project.\n" + _project_list(projects, None),
                options=_project_buttons(projects),
            )
        _set_active(company_id, user_id, chosen["id"])
        return reply(f"Now working on {chosen['name']}.", intent="project", project_id=chosen["id"])

    # Which project. Never guessed between several.
    active = user.get("active_project_id")
    project = next((p for p in projects if p["id"] == active), None)
    if project is None and len(projects) == 1:
        project = projects[0]
    if project is None:
        if not projects:
            return reply("You are not on any project yet. Ask your admin to add you.")
        return reply(
            "Which project is this about? Choose it, then send your message again.\n"
            + _project_list(projects, None),
            options=_project_buttons(projects),
        )
    project_id = project["id"]

    if msg.kind == "text" and _PDF_CMD.match(text):
        if services.send_document is None:
            return reply("Open Daily reports in the web app for the PDF.", project_id=project_id)
        found = _latest_pdf(company_id, project_id)
        if found is None:
            return reply("There is no daily report on this project yet.", project_id=project_id)
        name, data = found
        try:
            services.send_document(msg.sender, name, data)
        except Exception as exc:  # noqa: BLE001 - say so instead of going quiet
            log.warning("PDF not sent: %s", exc)
            return reply(
                "I could not send the PDF. Please try again.",
                status="failed",
                project_id=project_id,
            )
        _finish(company_id, row_id, reply=f"[file] {name}", intent="pdf", project_id=project_id)
        return name

    if msg.kind == "text" and _APPROVALS_CMD.match(text):
        pending = _decidable(company_id, user, project_id)
        if services.buttons and pending:
            # One message each, so a button sits under the text it approves.
            for a in pending[:-1]:
                services.send(msg.sender, f"{a.title}\n\n{a.detail}", options=approval_buttons(a))
            last = pending[-1]
            return reply(
                f"{last.title}\n\n{last.detail}",
                options=approval_buttons(last),
                intent="approvals",
                project_id=project_id,
            )
        return reply(_approvals_text(pending), intent="approvals", project_id=project_id)

    if msg.kind == "text" and (m := _DECIDE_CMD.match(text)):
        pending = _decidable(company_id, user, project_id)
        i = int(m.group(2))
        if not 1 <= i <= len(pending):
            return reply(_approvals_text(pending), project_id=project_id)
        approved = m.group(1).lower() == "approve"
        comment = m.group(3).strip() or None
        if not approved and not comment:
            return reply(
                "Say what needs fixing: 'reject 1 labour count is wrong'.", project_id=project_id
            )
        return reply(
            decide_by_id(
                company_id, user_id, pending[i - 1].id, approved=approved, comment=comment
            ),
            intent="approval_reply",
            project_id=project_id,
        )

    # Content.
    file_url = None
    kind = msg.kind
    if kind in {"voice", "photo", "file"} and msg.media_id:
        try:
            data, mime = services.download(msg.media_id)
            file_url = _store_media(
                company_id,
                project_id,
                services.channel,
                msg.message_id,
                data,
                msg.mime_type or mime,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("media download failed: %s", exc)
            return reply(
                "I could not download that file. Please send it again.",
                status="failed",
                project_id=project_id,
            )
        if kind == "voice":
            from app.llm import LLMError

            try:
                text = services.transcribe(data, f"voice{Path(file_url).suffix}").strip()
            except LLMError as exc:
                log.warning("transcription failed: %s", exc)
                return reply(
                    "I saved your voice note but could not transcribe it. Please "
                    "type the main points.",
                    status="failed",
                    project_id=project_id,
                    file_url=file_url,
                )
            if not text:
                return reply(
                    "The voice note was empty or unclear. Please send it again.",
                    project_id=project_id,
                    file_url=file_url,
                )

    if kind in {"photo", "file"} and not text:
        # A photo with no caption: keep it on the day's record. There is no
        # vision model yet, so nothing is read from it -- and the reply says so.
        from app.agents.site_report import record_update

        record_update(
            company_id,
            project_id,
            text="",
            sender_id=user_id,
            channel=services.channel,
            kind=kind,
            external_id=msg.message_id,
            received_at=msg.sent_at,
        )
        _attach_file(company_id, msg.message_id, file_url)
        return reply(
            "Saved. You can see it in Daily reports, under 'From site'. I can't read "
            "photos yet, so also send the work done, labour and material as a message.",
            intent="site_update",
            project_id=project_id,
            file_url=file_url,
        )

    if kind == "other" or not text:
        return reply(
            "I can read text, voice notes and photos. Send 'help' for more.", project_id=project_id
        )

    # The same workflow as the web app.
    from app.agents.graph import get_shared_graph
    from app.llm import LLMError

    graph = services.graph or get_shared_graph()
    config = {
        "configurable": {
            "thread_id": f"{services.channel}:{msg.message_id}",
            **(services.graph_config or {}),
        }
    }
    try:
        result = graph.invoke(
            {
                "message": text,
                "sender_role": project.get("role") or "site_engineer",
                "company_id": str(company_id),
                "user_id": str(user_id),
                "project_id": str(project_id),
                "project_name": project["name"],
                "channel": services.channel,
                "kind": "voice" if kind == "voice" else "text",
                "external_id": msg.message_id,
                "received_at": msg.sent_at.isoformat(),
            },
            config=config,
        )
    except LLMError as exc:
        log.warning("model unavailable for %s message: %s", services.channel, exc)
        return reply(
            "I could not process that right now. Please send it again in a few minutes.",
            status="failed",
            project_id=project_id,
            body=text,
            file_url=file_url,
        )

    _attach_file(company_id, msg.message_id, file_url)  # a captioned photo's update
    answer = result.get("reply") or "Noted."
    if kind == "voice":
        answer = f'Heard: "{text[:300]}"\n\n{answer}'
    return reply(
        answer,
        intent=(result.get("route") or {}).get("intent"),
        project_id=project_id,
        body=text,
        file_url=file_url,
    )
