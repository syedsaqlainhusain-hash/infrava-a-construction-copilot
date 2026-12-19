"""Outgoing email over SMTP (standard library only).

Used only after a person has approved what is being sent (rule 3). The
caller records every attempt in `outbound_messages`, sent or failed, so a
report that was approved but never arrived is visible rather than assumed.
"""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

from app.config import get_settings


class EmailError(RuntimeError):
    pass


def send_email(
    to: list[str], subject: str, body: str, attachment: tuple[str, bytes] | None = None
) -> None:
    """Send one email. `attachment` is (file name, PDF bytes)."""
    s = get_settings()
    if not s.email_enabled:
        raise EmailError("Email is not configured: set SMTP_HOST (and SMTP_USER/SMTP_PASSWORD).")
    sender = s.smtp_from or s.smtp_user
    if not sender:
        raise EmailError("Set SMTP_FROM or SMTP_USER: an email needs a From address.")
    if not to:
        raise EmailError("No recipients.")

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content(body)
    if attachment:
        name, data = attachment
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)

    try:
        if s.smtp_port == 465:
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                s.smtp_host, s.smtp_port, context=ssl.create_default_context(), timeout=30
            )
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30)
        with server:
            if s.smtp_port != 465 and s.smtp_starttls:
                server.starttls(context=ssl.create_default_context())
            if s.smtp_user:
                server.login(s.smtp_user, s.smtp_password)
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailError(f"Could not send email: {exc}") from exc
