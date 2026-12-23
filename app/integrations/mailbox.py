"""Reads real replies from the mailbox the emails are sent from (Gmail, or IMAP). Read-only: nothing is marked, moved or deleted.

Only mail from people Sprinto has written to is looked at. Everything else in the mailbox is skipped unread.
"""
from __future__ import annotations

import email
import imaplib
import re
from email.header import decode_header, make_header
from email.utils import parseaddr

from app import config, db, problems
from app.integrations import gmail

QUOTE = re.compile(r"^\s*(>|On .{5,200}wrote:\s*$|-{2,}\s*(Original|Forwarded) Message|From:\s.+|_{10,}\s*$)", re.I)


class MailboxError(Exception):
    service = "email"

    def __init__(self, message: str, kind: str = "connection"):
        super().__init__(message)
        self.kind = kind


def _imap() -> bool:
    s = config.settings
    return bool(s.imap_host and s.imap_user and s.imap_password)


def configured() -> bool:
    return gmail.reading() or _imap()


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


def _bring_in(person: dict, msg: email.message.Message, external_id: str | None = None, thread_id: str | None = None) -> int:
    from app.agents import replies
    body = new_words(plain_text(msg))[:5000]
    if not body:
        return 0
    subject = str(make_header(decode_header(msg.get("Subject", ""))))[:200]
    try:
        return int(not replies.ingest(person["company_id"], body, subject, simulated=False, external_id=external_id, thread_id=thread_id)["duplicate"])
    except (ValueError, LookupError):
        return 0


def _check_gmail(people: dict[str, dict]) -> int:
    found = 0
    try:
        for raw, mid, thread in gmail.new_messages(set(people)):
            msg = email.message_from_bytes(raw)
            person = people.get(parseaddr(msg.get("From", ""))[1].lower())
            if person:
                ours = db.one("SELECT company_id FROM messages WHERE thread_id = ? AND direction = 'out' ORDER BY id DESC LIMIT 1", (thread,))
                found += _bring_in(ours or person, msg, mid, thread)
    except gmail.GoogleError as exc:
        problems.record("email", exc.kind if exc.kind in problems.KINDS else "unexpected", str(exc), "reply")
        raise MailboxError("The mailbox could not be read", exc.kind) from exc
    problems.ok("email")
    return found


def check(connect=imaplib.IMAP4_SSL, force: bool = False) -> int:
    """Bring in new replies. Returns how many. The last message read is remembered, so none is read twice."""
    if not configured():
        return 0
    trouble = problems.open_for("email")
    if trouble and not force and (trouble["retry_at"] or "") > db.now_iso():  # it just failed: wait out the gap
        return 0
    people = {r["email"].lower(): r for r in db.q(
        "SELECT DISTINCT ct.email, ct.company_id FROM contacts ct JOIN messages m ON m.contact_id = ct.id AND m.direction = 'out' "
        "WHERE ct.email IS NOT NULL AND m.delivery <> 'simulated' AND m.delivered_to IS NULL")}
    if not people:
        return 0
    if gmail.reading():
        return _check_gmail(people)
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
                    found += _bring_in(people[sender], email.message_from_bytes(full[0][1]))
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
