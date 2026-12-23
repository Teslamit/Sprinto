"""Outbound email adapters.

Default is a simulated outbox: the message is recorded with
delivery="simulated" and nothing leaves the machine. Real SMTP delivery needs
SMTP credentials *and* OUTREACH_LIVE_SEND=true, so a configured mailbox can
never send by accident. Gmail sends once the Growth Lead signed in with Google and
switched sending on; it is used before SMTP. Demo (`*.example`) recipients are always simulated.
"""
from __future__ import annotations

import html
import smtplib
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage

from app import config
from app.integrations import gmail


class DeliveryError(Exception):
    """The email certainly did not go out."""

    def __init__(self, message: str, kind: str = "connection", bounced: bool = False):
        super().__init__(message)
        self.kind, self.bounced = kind, bounced


class DeliveryUnknown(Exception):
    """The connection broke while the email was being handed over: it may or may not have gone out."""


BUTTON = ("display:inline-block;padding:11px 18px;margin:4px 0;border-radius:8px;background:#2457d6;color:#ffffff;"
          "font-weight:600;text-decoration:none")


def html_from_text(body: str) -> str | None:
    """The approved text as HTML, with each offered time as a button. The words are exactly the approved ones; only
    emails that carry a booking link need this, so every other email stays plain text."""
    from app.agents.booking import LINK_RE, slot_url
    from app.agents.draft_checks import TIME_RE, offered_times
    m = LINK_RE.search(body)
    if not m:
        return None
    link = m[0]
    starts = {t["text"]: t["start"] for t in offered_times(body, datetime.now(timezone.utc).isoformat())}
    blocks = []
    for para in body.split("\n\n"):
        lines = []
        for line in para.split("\n"):
            t = TIME_RE.search(line)
            if line.strip().startswith("•") and t and t[0] in starts:
                lines.append(f'<a href="{html.escape(slot_url(link, starts[t[0]]))}" style="{BUTTON}">{html.escape(t[0])}</a>')
            elif link in line:
                before = html.escape(line.split(link)[0].strip().rstrip(":"))
                lines.append(f'<a href="{html.escape(link)}" style="color:#2457d6">{before}</a>')
            else:
                lines.append(html.escape(line))
        blocks.append(f'<p style="margin:0 0 16px">{"<br>".join(lines)}</p>')
    return ('<div style="font:15px/1.55 -apple-system,Segoe UI,Arial,sans-serif;color:#1b2540;max-width:560px">'
            + "".join(blocks) + "</div>")


def live() -> bool:
    """Approved emails really leave: through Gmail, or through the mail server that is set up."""
    return gmail.sending() or config.settings.smtp_enabled


def deliver(to_email: str, subject: str, body: str, contact_id: int | None = None) -> tuple[str, str, str | None]:
    """Return (delivery mode, message id, conversation id). With `contact_id`, Gmail keeps the email in that person's conversation."""
    s = config.settings
    if not live() or to_email.lower().endswith(".example"):
        return "simulated", f"sim-{uuid.uuid4().hex[:12]}", None
    msg = EmailMessage()
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)
    rich = html_from_text(body)
    if rich:
        msg.add_alternative(rich, subtype="html")
    if gmail.sending():
        try:
            return ("gmail", *gmail.send(msg, contact_id))
        except gmail.GoogleError as exc:
            if exc.maybe_sent:
                raise DeliveryUnknown(str(exc)) from exc
            raise DeliveryError(str(exc), "bad_data" if exc.kind == "missing" else exc.kind) from exc
    msg["From"] = s.smtp_from
    msg_id = f"<{uuid.uuid4().hex}@sprinto-growth-agent>"
    msg["Message-ID"] = msg_id
    try:
        smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)  # type: ignore[arg-type]
    except (smtplib.SMTPException, OSError) as exc:
        raise DeliveryError(f"The mail server could not be reached ({exc.__class__.__name__})") from exc
    try:
        try:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password or "")
        except (smtplib.SMTPException, OSError) as exc:
            raise DeliveryError(f"The mail server did not accept the connection or sign-in ({exc.__class__.__name__})") from exc
        try:
            smtp.send_message(msg)
        except smtplib.SMTPRecipientsRefused as exc:
            raise DeliveryError("The mail server refused this address", "bad_data", bounced=True) from exc
        except smtplib.SMTPResponseException as exc:  # a clear "no" from the server
            raise DeliveryError(f"The mail server refused the email (code {exc.smtp_code})", "limit" if exc.smtp_code in (421, 450, 451, 452) else "bad_data") from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise DeliveryUnknown(f"The connection broke while sending ({exc.__class__.__name__})") from exc
    finally:
        try:
            smtp.quit()
        except (smtplib.SMTPException, OSError):
            pass
    return "smtp", msg_id, None
