"""Safety checks for one waiting email, run again every time it is listed, opened, approved and sent.

A draft can go stale while it waits: the times it offers pass, someone books the slot, or it turns out to call the
company by its website tagline. Each finding has a level:
  * block   - the email must not leave like this; `fix` names the one action that repairs it
  * confirm - the person approving has to say yes to something first (an address nobody has verified)
  * warn    - worth a look, never in the way
Fixes change the draft, never approve it.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from app import config, db
from app.agents import learning, scheduling
from app.agents.scheduling import IST

UNCONFIRMED = {"unknown", "unverified"}
TIME_RE = re.compile(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec), "
                     r"(\d{2}):(\d{2}) IST\b")
PRIVATE_RE = re.compile(r"\s*\((?:conflicts|back-to-back) with “[^”\n]+”[^\n.]*\)", re.I)
SUBJECT_AT = re.compile(r"\bat (.+)$")


MAX_WORDS = {"initial": 150, "follow_up": 120, "reply": 220}
# What an email from the agent may never say. "Links" allows only the person's own booking link.
CLAIMS = [
    ("links", "a link", re.compile(r"\b(?:https?://|www\.)[^\s)>\]]+", re.I)),
    ("price", "a price", re.compile(r"[$€£₹]\s?\d[\d,.]*\s?[kKmM]?\b|\b\d[\d,.]*\s?(?:usd|eur|inr|gbp|dollars|rupees)\b|\b(?:usd|eur|inr|rs\.?)\s?\d[\d,.]*", re.I)),
    ("discount", "a discount", re.compile(r"\bdiscount(?:s|ed)?\b|\b\d+% off\b|\bfree (?:trial|month|of charge)\b|\bspecial offer\b|\blimited[- ]time\b", re.I)),
    ("guarantee", "a guarantee", re.compile(r"\bguarantee(?:s|d)?\b|\brisk[- ]free\b|\b100% (?:safe|secure|compliant)\b", re.I)),
    ("percent", "a percentage", re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|percent\b)", re.I)),
]


def _claims(d: dict) -> list[tuple[str, str]]:
    """(what it is, the exact words) for everything in the email that may not be there."""
    from app.agents.booking import LINK_RE
    text = LINK_RE.sub("", f"{d['subject']}\n{d['body']}")
    return [(label, m[0]) for _, label, pattern in CLAIMS for m in [pattern.search(text)] if m]


def _content_checks(d: dict) -> list[dict]:
    """Length and forbidden claims. The agent's own words are stopped; words the Growth Lead typed are only pointed out."""
    out, agent = [], f"{d['original_subject'] or ''}\n{d['original_body'] or ''}"
    n, most = learning.word_count(d["body"]), MAX_WORDS.get(d["kind"], 220)
    if n > most:
        mine = learning.word_count(d["original_body"] or "") > most
        out.append({"key": "length", "level": "block" if mine and d["kind"] == "initial" else "warn", "title": f"This email is long: {n} words",
                    "detail": f"Short emails get read. The most for this kind is {most} words",
                    "fix": {"kind": "length", "label": "Shorten it"}})
    found = _claims(d)
    if found:
        stop = [x for x in found if x[1] in agent]
        shown = stop or found
        what = learning_join([f"{label} (“{words}”)" for label, words in shown])
        out.append({"key": "claims", "level": "block" if stop else "warn", "title": "This email contains " + what,
                    "detail": "Emails go out without links, prices, discounts, guarantees or percentages" if stop
                    else "You wrote this yourself, so it can go out. Check that it is right",
                    "fix": {"kind": "claims", "label": "Take it out"}})
    return out


def learning_join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def offered_times(body: str, written_at: str) -> list[dict]:
    """The times this email offers (or accepts), with the year worked out from when it was written.
    A time the prospect suggested ("Thanks for suggesting ...") is a quote, not an offer."""
    ref = datetime.fromisoformat(written_at)
    out = []
    for m in TIME_RE.finditer(body):
        if re.search(r"suggesting\s*$", body[:m.start()], re.I):
            continue
        best = None
        for year in (ref.year, ref.year + 1, ref.year - 1):
            try:
                dt = datetime.strptime(f"{m[2]} {m[3]} {year} {m[4]}:{m[5]}", "%d %b %Y %H:%M").replace(tzinfo=IST)
            except ValueError:
                continue
            if dt.strftime("%a") == m[1] and (best is None or abs(dt - ref) < abs(best - ref)):
                best = dt
        if best:
            out.append({"text": m[0], "start": best.astimezone(timezone.utc)})  # stored times are compared as UTC text
    return out


def _wrong_name(d: dict, company: dict) -> str | None:
    """The name in "... at <name>" when it is not this company's (for example a scraped website tagline).
    Only the agent's own subject is judged: a subject the Growth Lead wrote is their choice."""
    if d["kind"] != "initial" or d["subject"].strip() != (d["original_subject"] or "").strip():
        return None
    m = SUBJECT_AT.search(d["subject"].strip())
    if not m:
        return None
    norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())  # noqa: E731
    used, name, root = norm(m[1]), norm(company.get("name")), norm((company.get("domain") or "").split(".")[0])
    if not used or not name or used == name or name in used or used in name or (root and (root in used or used in root)):
        return None
    return m[1].strip()


def _rule_phrases(d: dict, prefs: list[dict]) -> list[str]:
    text = f"{d['subject']}\n{d['body']}".lower()
    return [p["value"] for p in prefs if p["kind"] == "avoid_phrase" and p["value"].lower() in text]


def check(d: dict, company: dict | None, contact: dict | None, *, prefs: list[dict] | None = None,
          full: bool = False, viewing: bool = False) -> list[dict]:
    """`full` also asks the calendar whether each offered time is still free (used on open, approve and send; the list
    only checks the clock, because a live calendar call per row would be slow). `viewing` may reuse a calendar reading of
    the last half minute. Approving and sending never pass it, so they always ask the calendar again."""
    out: list[dict] = []
    company = company or {}
    prefs = learning.active_preferences() if prefs is None else prefs
    times = offered_times(d["body"], d["created_at"])
    if times:
        lead = timedelta(hours=scheduling.rules()["min_lead_hours"])
        now = scheduling.utcnow()
        gone = [t for t in times if t["start"] < now + lead]
        taken = []
        if full:
            bad_starts = scheduling.taken([t["start"] for t in times if t not in gone], is_demo=bool(company.get("is_demo")),
                                          exclude_meeting=d.get("meeting_id"), recent=viewing)
            taken = [t for t in times if t not in gone and t["start"] in bad_starts]
        if gone or taken:
            held = bool(d.get("meeting_id"))
            bad = gone + taken
            n = len(bad)
            what = f"{n} of the {len(times)} times offered" if len(times) > 1 else "The time in this email"
            verb = ("have" if n > 1 else "has") + " passed" if not taken else ("are" if n > 1 else "is") + " no longer available"
            out.append({"key": "times", "level": "block", "title": f"{what} {verb}",
                        "detail": ", ".join(t["text"] for t in bad),
                        "fix": {"kind": "times", "label": "Offer new times" if held else "Get new times"}})
    if PRIVATE_RE.search(d["body"]):
        out.append({"key": "private", "level": "block", "title": "This email names a private event from your calendar",
                    "detail": PRIVATE_RE.search(d["body"])[0].strip(" ()"), "fix": {"kind": "private", "label": "Remove it"}})
    wrong = _wrong_name(d, company)
    if wrong:
        out.append({"key": "name", "level": "block", "title": f"The email calls {company['name']} by its website tagline",
                    "detail": f"“{wrong}”", "fix": {"kind": "name", "label": f"Use “{company['name']}”"}})
    status = ((contact or {}).get("email_status") or "").replace("demo-", "")
    if contact and contact.get("email"):
        if status == "invalid":
            out.append({"key": "address", "level": "block", "title": "This address was checked and does not work",
                        "detail": contact["email"], "fix": {"kind": "contact", "label": "Change the contact"}})
        elif not config.FIXED_RECIPIENT and status in UNCONFIRMED and contact.get("source") != "manual" and not contact.get("address_confirmed_at"):
            out.append({"key": "address", "level": "confirm", "title": "Nobody has verified this address",
                        "detail": contact["email"], "fix": {"kind": "address", "label": "Confirm address"}})
    out += _content_checks(d)
    phrases = _rule_phrases(d, prefs)
    if phrases:
        out.append({"key": "rule", "level": "warn", "title": "Written before your rule to avoid " + " and ".join(f"“{p}”" for p in phrases),
                    "detail": "", "fix": {"kind": "rule", "label": "Apply the rule"}})
    return out


def blocking(checks: list[dict]) -> list[dict]:
    return [c for c in checks if c["level"] in ("block", "confirm")]


# ---------------------------------------------------------------- fixes

def _fresh_times(body: str, d: dict, company: dict) -> str:
    slots = scheduling.propose_slots(3, is_demo=bool(company.get("is_demo")), exclude_meeting=d.get("meeting_id"))
    if not slots:
        raise ValueError("No free time follows your scheduling rules in the next two weeks. Free up your calendar, then try again.")
    lines, done, out = [f"• {s['label']}" for s in slots], False, []
    for line in body.split("\n"):
        if line.strip().startswith("•") and TIME_RE.search(line):
            if not done:
                out += lines
                done = True
            continue
        out.append(line)
    return "\n".join(out) if done else body


def apply_fix(draft_id: int, kind: str) -> dict:
    """Repair one finding. The agent's text and the current text get the same change, so the learning agent never
    mistakes a repair for one of the Growth Lead's own edits. An approved email goes back to waiting."""
    d = db.one("SELECT * FROM drafts WHERE id = ?", (draft_id,))
    if not d:
        raise LookupError("Draft not found")
    if d["status"] not in ("draft", "approved"):
        raise ValueError(f"A {d['status']} draft can't be changed")
    company = db.one("SELECT * FROM companies WHERE id = ?", (d["company_id"],)) or {}
    subject, body, note = (d["subject"], d["original_subject"]), (d["body"], d["original_body"]), ""
    if kind == "times":
        if d["meeting_id"] or not re.search(r"^\s*•.*IST", d["body"], re.M):
            sender = db.get_setting("sender_name", "Alex from Sprinto")
            slots = scheduling.propose_slots(3, is_demo=bool(company.get("is_demo")), exclude_meeting=d["meeting_id"])
            if not slots:
                raise ValueError("No free time follows your scheduling rules in the next two weeks.")
            greeting = learning.parse_body(d["body"])["greeting"] or "Hi there,"
            new = "\n\n".join([greeting, "The time we discussed no longer works on my side, sorry about that. Would one of these suit you instead?",
                               "\n".join(f"• {s['label']}" for s in slots), f"Best,\n{sender}"])
            body = (new, new)
            if d["meeting_id"]:  # the held slot is gone: release it so the calendar is honest
                m = db.one("SELECT status FROM meetings WHERE id = ?", (d["meeting_id"],))
                if m and m["status"] == "tentative":
                    scheduling.cancel(d["meeting_id"], "The held time passed before the reply was sent")
                db.update("drafts", draft_id, {"meeting_id": None})
        else:
            body = tuple(_fresh_times(b, d, company) for b in body)
        body = tuple(PRIVATE_RE.sub("", b) for b in body)
        note = "New times from your calendar"
    elif kind == "private":
        body = tuple(PRIVATE_RE.sub("", b) for b in body)
        note = "Removed a private calendar event"
    elif kind == "name":
        wrong = _wrong_name(d, company)
        if wrong:
            subject = tuple(s.replace(wrong, company["name"]) for s in subject)
            body = tuple(b.replace(wrong, company["name"]) for b in body)
        note = "Corrected the company name"
    elif kind == "rule":
        contact = db.one("SELECT first_name, name FROM contacts WHERE id = ?", (d["contact_id"],)) if d["contact_id"] else {}
        rules = [p for p in learning.active_preferences() if p["kind"] == "avoid_phrase"]
        first = (contact or {}).get("first_name") or ((contact or {}).get("name") or "there").split(" ")[0]
        sender = db.get_setting("sender_name", "Alex from Sprinto")
        pairs = []
        for s, b in zip(subject, body):
            struct, _ = learning.apply_preferences(learning.struct_from_text(s, b), rules)
            pairs.append(struct.render(first, company.get("name", ""), sender))
        subject, body = tuple(p[0] for p in pairs), tuple(p[1] for p in pairs)
        note = "Applied your writing rule"
    elif kind in ("claims", "length"):
        contact = db.one("SELECT first_name, name FROM contacts WHERE id = ?", (d["contact_id"],)) if d["contact_id"] else {}
        first = (contact or {}).get("first_name") or ((contact or {}).get("name") or "there").split(" ")[0]
        sender = db.get_setting("sender_name", "Alex from Sprinto")
        if kind == "claims":
            words = [w for _, w in _claims(d)]
            clean = lambda s: "\n".join(" ".join(x for x in learning.split_sentences(line) if not any(w in x for w in words)) if line.strip() else ""  # noqa: E731
                                        for line in (s or "").split("\n"))
            body = tuple(re.sub(r"\n{3,}", "\n\n", clean(b)).strip() for b in body)
            for w in words:
                subject = tuple(re.sub(r"\s{2,}", " ", (s or "").replace(w, "")).strip(" :-") or f"Compliance at {company.get('name', '')}" for s in subject)
            note = "Took out what an email may not say"
        else:
            pairs = []
            for s, b in zip(subject, body):
                struct = learning.struct_from_text(s, b or "")
                learning.enforce_length(struct, MAX_WORDS.get(d["kind"], 220))
                pairs.append(struct.render(first, company.get("name", ""), sender))
            subject, body = tuple(p[0] for p in pairs), tuple(p[1] for p in pairs)
            note = "Shortened the email"
    else:
        raise ValueError("Unknown fix")
    if (subject[0], body[0]) == (d["subject"], d["body"]):
        return db.one("SELECT * FROM drafts WHERE id = ?", (draft_id,))
    now = db.now_iso()
    fields = {"subject": subject[0], "original_subject": subject[1], "body": body[0], "original_body": body[1], "updated_at": now}
    if d["status"] == "approved":
        fields.update({"status": "draft", "approved_at": None, "approved_hash": None})
        if d["kind"] == "initial":
            from app import orchestrator as orch
            orch.transition(d["company_id"], "awaiting_approval", "changed after approval", agent="approval",
                            next_action="Review and approve email")
    db.update("drafts", draft_id, fields)
    version = (db.scalar("SELECT MAX(version) FROM draft_versions WHERE draft_id = ?", (draft_id,)) or 0) + 1
    db.insert("draft_versions", {"draft_id": draft_id, "version": version, "subject": subject[0], "body": body[0],
                                 "author": "agent", "note": note, "created_at": now})
    db.log_event("approval", "gate", f"{note} in draft #{draft_id}; it still needs approval", company_id=d["company_id"])
    return db.one("SELECT * FROM drafts WHERE id = ?", (draft_id,))


def waiting_matches() -> dict[str, list[int]]:
    """For each active "avoid this phrase" rule, the first emails still waiting that contain it."""
    prefs = [p for p in learning.active_preferences() if p["kind"] == "avoid_phrase"]
    rows = db.q("SELECT id, subject, body FROM drafts WHERE status = 'draft' AND kind = 'initial'")
    return {p["value"]: [r["id"] for r in rows if p["value"].lower() in f"{r['subject']}\n{r['body']}".lower()] for p in prefs}
