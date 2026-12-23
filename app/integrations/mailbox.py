"""Reads real replies from the mailbox the emails are sent from (IMAP). Read-only: nothing is marked, moved or deleted.

Only mail from people Sprinto has written to is looked at. Everything else in the mailbox is skipped unread.
"""
from __future__ import annotations

import email
import imaplib
import re
from email.header import decode_header, make_header
from email.utils import parseaddr

from app import config, db, problems

QUOTE = re.compile(r"^\s*(>|On .{5,200}wrote:\s*$|-{2,}\s*(Original|Forwarded) Message|From:\s.+|_{10,}\s*$)", re.I)


class MailboxError(Exception):
    service = "email"

    def __init__(self, message: str, kind: str = "connection"):
        super().__init__(message)
        self.kind = kind


def configured() -> bool:
    s = config.settings
    return bool(s.imap_host and s.imap_user and s.imap_password)


def new_words(text: str) -> str:
    """What the person wrote, without the quoted history below it."""
    out = []
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        if QUOTE.match(line):
            break
        out.append(line)
    return "\n".join(out).strip()


def plain_text(msg: email.message.Message) -> str:
    html = ""
    for part in msg.walk():
        if part.get_content_maintype() != "text" or part.get_filename():
            continue
        raw = part.get_payload(decode=True) or b""
        text = raw.decode(part.get_content_charset() or "utf-8", "replace")
        if part.get_content_type() == "text/plain":
            return text
        html = html or text
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", html)))


def check(connect=imaplib.IMAP4_SSL) -> int:
    """Bring in new replies. Returns how many. The last message read is remembered, so none is read twice."""
    from app.agents import replies
    if not configured():
        return 0
    people = {r["email"].lower(): r for r in db.q(
        "SELECT DISTINCT ct.email, ct.company_id FROM contacts ct JOIN messages m ON m.contact_id = ct.id AND m.direction = 'out' WHERE ct.email IS NOT NULL")}
    if not people:
        return 0
    s, found = config.settings, 0
    try:
        box = connect(s.imap_host)
        try:
            box.login(s.imap_user, s.imap_password)
            box.select("INBOX", readonly=True)
            last = db.get_setting("mailbox_last_uid")
            if last is None:  # first connection: start from today instead of reading the whole mailbox
                _, data = box.uid("SEARCH", None, "ALL")
                uids = [int(u) for u in (data[0] or b"").split()]
                db.set_setting("mailbox_last_uid", max(uids, default=0))
                return 0
            _, data = box.uid("SEARCH", None, f"UID {int(last) + 1}:*")
            for uid in sorted(int(u) for u in (data[0] or b"").split() if int(u) > int(last)):
                _, head = box.uid("FETCH", str(uid), "(BODY.PEEK[HEADER.FIELDS (FROM)])")
                sender = parseaddr(email.message_from_bytes(head[0][1]).get("From", ""))[1].lower() if head and head[0] else ""
                if sender in people:
                    _, full = box.uid("FETCH", str(uid), "(BODY.PEEK[])")
                    msg = email.message_from_bytes(full[0][1])
                    body = new_words(plain_text(msg))[:5000]
                    if body:
                        subject = str(make_header(decode_header(msg.get("Subject", ""))))[:200]
                        try:
                            found += not replies.ingest(people[sender]["company_id"], body, subject, simulated=False)["duplicate"]
                        except (ValueError, LookupError):
                            pass
                db.set_setting("mailbox_last_uid", uid)
        finally:
            try:
                box.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
    except (imaplib.IMAP4.error, OSError) as exc:
        problems.record("email", "connection", f"The mailbox could not be read ({exc.__class__.__name__})", "reply")
        raise MailboxError("The mailbox could not be read") from exc
    return found
