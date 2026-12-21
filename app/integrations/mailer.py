"""Outbound email adapters.

Default is a simulated outbox: the message is recorded with
delivery="simulated" and nothing leaves the machine. Real SMTP delivery needs
SMTP credentials *and* OUTREACH_LIVE_SEND=true, so a configured mailbox can
never send by accident. Demo (`*.example`) recipients are always simulated.
"""
from __future__ import annotations

import smtplib
import uuid
from email.message import EmailMessage

from app import config


class DeliveryError(Exception):
    pass


def deliver(to_email: str, subject: str, body: str) -> tuple[str, str]:
    """Return (delivery mode, message id)."""
    s = config.settings
    if not s.smtp_enabled or to_email.endswith(".example"):
        return "simulated", f"sim-{uuid.uuid4().hex[:12]}"
    msg = EmailMessage()
    msg["From"] = s.smtp_from
    msg["To"] = to_email
    msg["Subject"] = subject
    msg_id = f"<{uuid.uuid4().hex}@sprinto-growth-agent>"
    msg["Message-ID"] = msg_id
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:  # type: ignore[arg-type]
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password or "")
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise DeliveryError(f"SMTP delivery failed: {exc.__class__.__name__}") from exc
    return "smtp", msg_id
