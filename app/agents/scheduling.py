"""Scheduling Agent.

The rules are code, not prompts: 30-minute meetings, weekdays only,
10:00–18:00 IST, never back-to-back (a configurable buffer must separate
meetings), never in the past, never over a calendar conflict. A time a
prospect proposes is checked against the same rules before anything is held.

Meetings proposed by the agent are held as *tentative* and only become
*confirmed* once the Growth Lead approves and sends the confirmation email.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone

from app import config, db, problems
from app import orchestrator as orch
from app.agents import controls
from app.integrations import calendar as cal
from app.integrations import mailer

IST = timezone(timedelta(hours=5, minutes=30), "IST")
DURATION = timedelta(minutes=30)
DAY_START, DAY_END = time(10, 0), time(18, 0)
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class SchedulingError(Exception):
    def __init__(self, message: str, violations: list[str] | None = None, alternatives: list[dict] | None = None):
        super().__init__(message)
        self.violations = violations or []
        self.alternatives = alternatives or []


class CalendarDown(SchedulingError):
    """The real calendar is not answering. Booking blind could double-book, so the step waits instead."""
    service, kind = "calendar", "down"


def rules() -> dict:
    return db.get_setting("scheduling", {"buffer_minutes": 30, "min_lead_hours": 2, "horizon_days": 14})


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def fmt(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%a %d %b, %H:%M IST")


def parse_iso(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError) as exc:
        raise SchedulingError("Invalid date/time") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)  # naive times are interpreted as IST
    return dt.astimezone(timezone.utc)


def _calendar(is_demo: bool):
    """A demo company stays on the practice calendar, unless its emails really leave for the fixed address. Then its call is real too."""
    return cal.get_calendar(for_demo_company=is_demo and not (config.FIXED_RECIPIENT and mailer.live()))


def _busy(start: datetime, end: datetime, is_demo: bool, exclude_meeting: int | None, *, recent: bool = False) -> list[tuple[datetime, datetime, str]]:
    adapter = _calendar(is_demo)
    read = lambda fn: problems.call("calendar", "schedule", fn)  # noqa: E731
    try:
        blocks = list(adapter.busy(start, end) if adapter.simulated else cal.recent_busy(adapter, start, end, read) if recent
                      else read(lambda: adapter.busy(start, end)))
    except (cal.CalendarError, problems.ServicePaused) as exc:
        raise CalendarDown("Your calendar can't be read right now, so no time is offered or booked until it works again") from exc
    meetings = db.q("SELECT m.*, c.name AS company FROM meetings m JOIN companies c ON c.id = m.company_id "
                    "WHERE m.status IN ('confirmed','tentative') AND m.end_utc > ? AND m.start_utc < ?",
                    (start.isoformat(), end.isoformat()))
    for m in meetings:
        if m["id"] == exclude_meeting:
            s = datetime.fromisoformat(m["start_utc"])
            blocks = [b for b in blocks if b[0] != s]  # the meeting itself as seen by an external calendar
            continue
        blocks.append((datetime.fromisoformat(m["start_utc"]), datetime.fromisoformat(m["end_utc"]),
                       f"Meeting with {m['company']}"))
    return blocks


def violations(start: datetime, *, is_demo: bool = True, exclude_meeting: int | None = None,
               now: datetime | None = None, r: dict | None = None, blocks: list | None = None) -> list[str]:
    """Every rule this start time breaks. `r` and `blocks` let a caller checking many times load them once."""
    r = r or rules()
    now = now or utcnow()
    end = start + DURATION
    local, local_end = start.astimezone(IST), end.astimezone(IST)
    out: list[str] = []
    if start < now + timedelta(hours=r["min_lead_hours"]):
        out.append("Too soon or in the past (needs at least %d hours' notice)" % r["min_lead_hours"])
    if local.weekday() >= 5:
        out.append(f"{local.strftime('%A')} is a weekend — weekdays only")
    if local.time() < DAY_START or local_end.time() > DAY_END or local_end.date() != local.date():
        out.append("Outside working hours (10:00–18:00 IST)")
    buffer = timedelta(minutes=r["buffer_minutes"])
    if blocks is None:
        blocks = _busy(start - buffer - timedelta(hours=1), end + buffer + timedelta(hours=1), is_demo, exclude_meeting)
    for b_start, b_end, title in blocks:
        if b_start < end and b_end > start:
            out.append(f"Conflicts with “{title}” ({fmt(b_start)}–{b_end.astimezone(IST).strftime('%H:%M')})")
        elif b_start < end + buffer and b_end > start - buffer:
            out.append(f"Back-to-back with “{title}” — needs a {r['buffer_minutes']}-minute gap")
    return out


def taken(starts: list[datetime], *, is_demo: bool = True, exclude_meeting: int | None = None, recent: bool = False) -> list[datetime]:
    """The start times that break a rule, with one look at the calendar for all of them. `recent` is only for showing a page."""
    if not starts:
        return []
    r = rules()
    room = timedelta(minutes=r["buffer_minutes"]) + timedelta(hours=1)
    blocks = _busy(min(starts) - room, max(starts) + DURATION + room, is_demo, exclude_meeting, recent=recent)
    return [s for s in starts if violations(s, is_demo=is_demo, r=r, blocks=blocks)]


def propose_slots(n: int = 3, *, is_demo: bool = True, after: datetime | None = None,
                  exclude_meeting: int | None = None) -> list[dict]:
    r = rules()
    start = max(after or utcnow(), utcnow())
    day = start.astimezone(IST).date()
    slots: list[dict] = []
    # one look at the calendar for the whole period, not one for every time that is tried
    room = timedelta(minutes=r["buffer_minutes"]) + timedelta(hours=1)
    blocks = _busy(start - room, start + timedelta(days=r["horizon_days"] + 8), is_demo, exclude_meeting)
    for _ in range(r["horizon_days"] + 7):
        if len(slots) >= n:
            break
        if day.weekday() < 5:
            t = datetime.combine(day, DAY_START, IST)
            while t.astimezone(IST).time() <= time(17, 30):
                cand = t.astimezone(timezone.utc)
                if cand > start and not violations(cand, is_demo=is_demo, r=r, blocks=blocks):
                    slots.append({"start": cand.isoformat(), "label": fmt(cand)})
                    break  # one slot per day spreads options across the week
                t += timedelta(minutes=30)
        day += timedelta(days=1)
    return slots


def free_days(n_days: int = 8, *, is_demo: bool = True, exclude_meeting: int | None = None) -> list[dict]:
    """The next working days with every start time that breaks no rule, so a person can pick a day, then a time."""
    r, now = rules(), utcnow()
    day = now.astimezone(IST).date()
    blocks = _busy(now, now + timedelta(days=n_days * 2 + 4), is_demo, exclude_meeting)
    out: list[dict] = []
    while len(out) < n_days:
        if day.weekday() < 5:
            t, times = datetime.combine(day, DAY_START, IST), []
            while t.time() <= time(17, 30):
                cand = t.astimezone(timezone.utc)
                if not violations(cand, is_demo=is_demo, now=now, r=r, blocks=blocks):
                    times.append({"start": cand.isoformat(), "time": t.strftime("%H:%M"), "label": fmt(cand)})
                t += timedelta(minutes=30)
            out.append({"day": day.isoformat(), "times": times})
        day += timedelta(days=1)
    return out


def _company(company_id: int) -> dict:
    c = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    if not c:
        raise SchedulingError("Company not found")
    if c["opted_out"]:
        raise SchedulingError("This prospect has opted out")
    return c


def _guest(email: str | None, adapter) -> str | None:
    """Who gets the calendar invitation. It follows the same switch as the emails: nobody real hears from Sprinto before that."""
    if adapter.simulated or not email:
        return email
    if not mailer.live() or (email.lower().endswith(".example") and not config.FIXED_RECIPIENT):
        return None
    return controls.redirect(email)[0]  # with the test inbox on, the invitation goes there too


def book(company_id: int, start_value: str | datetime, *, tentative: bool = False, actor: str = "schedule",
         notes: str | None = None, booked_by: str = "you", contact_id: int | None = None) -> dict:
    company = _company(company_id)
    start = start_value if isinstance(start_value, datetime) else parse_iso(start_value)
    problems = violations(start, is_demo=bool(company["is_demo"]))
    if problems:
        raise SchedulingError("That time breaks the scheduling rules", problems,
                              propose_slots(3, is_demo=bool(company["is_demo"]), after=start - timedelta(days=1)))
    contact = (db.one("SELECT * FROM contacts WHERE id = ?", (contact_id,)) if contact_id else None) or \
        db.one("SELECT * FROM contacts WHERE company_id = ? AND is_primary = 1", (company_id,))
    adapter = _calendar(bool(company["is_demo"]))
    title = f"Sprinto intro — {company['name']}"
    adapter.request_key = f"sprinto-{company_id}-{start.isoformat()}"  # the same booking can never make two events
    guest = None if tentative else _guest((contact or {}).get("email"), adapter)
    try:
        external = adapter.create_event(start, start + DURATION, title, guest)
    except cal.CalendarError as exc:
        raise SchedulingError(f"Calendar error: {exc}") from exc
    now = db.now_iso()
    mid = db.insert("meetings", {
        "company_id": company_id, "contact_id": (contact or {}).get("id"), "start_utc": start.isoformat(),
        "end_utc": (start + DURATION).isoformat(), "status": "tentative" if tentative else "confirmed",
        "provider": adapter.name, "simulated": 1 if adapter.simulated else 0, "external_id": external,
        "notes": notes, "created_at": now, "updated_at": now, "booked_by": booked_by,
        "video_link": getattr(adapter, "video_link", None), "invited_at": now if guest and not adapter.simulated else None})
    twin = db.one("SELECT id FROM meetings WHERE id < ? AND status IN ('confirmed','tentative') AND start_utc < ? AND end_utc > ?",
                  (mid, (start + DURATION).isoformat(), start.isoformat()))
    if twin:  # somebody else took this slot in the same second: the earlier booking keeps it
        db.update("meetings", mid, {"status": "cancelled", "notes": "Another call took this time first"})
        if external:
            adapter.cancel_event(external)
        raise SchedulingError("That time was taken a moment ago", ["Another call took this time first"],
                              propose_slots(3, is_demo=bool(company["is_demo"])))
    sim = " on the demo calendar (simulated)" if adapter.simulated else f" on {adapter.label}"
    db.log_event(actor, "decision", f"{'Held' if tentative else 'Booked'} {fmt(start)}{sim}" +
                 (" — confirmed once the confirmation email is approved and sent" if tentative else "") +
                 (". No invitation was sent, because sending is off" if not tentative and not adapter.simulated and contact and not guest else ""),
                 company_id=company_id, detail={"meeting_id": mid})
    if not tentative:
        orch.transition(company_id, "meeting_booked", "meeting confirmed", agent=actor,
                        next_action=f"Intro call {fmt(start)}")
        orch.enqueue("crm", company_id=company_id, input={"reason": "meeting"})
    return db.one("SELECT * FROM meetings WHERE id = ?", (mid,))


def confirm(meeting_id: int, actor: str = "schedule") -> None:
    m = db.one("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
    if not m or m["status"] != "tentative":
        return
    db.update("meetings", meeting_id, {"status": "confirmed", "updated_at": db.now_iso()})
    if not m["simulated"] and m["external_id"]:
        guest = db.one("SELECT email FROM contacts WHERE id = ?", (m["contact_id"],))
        try:
            adapter = cal.calendar_of(m)
            to = _guest((guest or {}).get("email"), adapter)
            if to and hasattr(adapter, "invite"):
                adapter.invite(m["external_id"], to)
                db.update("meetings", meeting_id, {"invited_at": db.now_iso()})
        except cal.CalendarError as exc:
            problems.record("calendar", exc.kind, str(exc), "schedule")
            db.log_event(actor, "error", "The call is booked, but the calendar invitation was not sent", company_id=m["company_id"])
    start = datetime.fromisoformat(m["start_utc"])
    db.log_event(actor, "decision", f"Meeting confirmed for {fmt(start)}" + (" (simulated calendar)" if m["simulated"] else ""),
                 company_id=m["company_id"])
    orch.transition(m["company_id"], "meeting_booked", "prospect confirmed", agent=actor, next_action=f"Intro call {fmt(start)}")
    orch.enqueue("crm", company_id=m["company_id"], input={"reason": "meeting"})


def reschedule(meeting_id: int, new_start: str | datetime, actor: str = "schedule", by: str = "you") -> dict:
    m = db.one("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
    if not m or m["status"] not in ("confirmed", "tentative"):
        raise SchedulingError("Only upcoming meetings can be rescheduled")
    company = _company(m["company_id"])
    start = new_start if isinstance(new_start, datetime) else parse_iso(new_start)
    problems = violations(start, is_demo=bool(company["is_demo"]), exclude_meeting=meeting_id)
    if problems:
        raise SchedulingError("That time breaks the scheduling rules", problems,
                              propose_slots(3, is_demo=bool(company["is_demo"]), exclude_meeting=meeting_id))
    try:
        if m["external_id"]:
            cal.calendar_of(m).update_event(m["external_id"], start, start + DURATION)
    except cal.CalendarError as exc:
        raise SchedulingError(f"Calendar error: {exc}") from exc
    old = datetime.fromisoformat(m["start_utc"])
    db.update("meetings", meeting_id, {"start_utc": start.isoformat(), "end_utc": (start + DURATION).isoformat(),
                                       "updated_at": db.now_iso()})
    db.log_event(actor, "decision", ("The prospect moved the call" if by == "prospect" else "Rescheduled") + f" from {fmt(old)} to {fmt(start)}" + (" (simulated)" if m["simulated"] else ""),
                 company_id=m["company_id"])
    if m["status"] == "confirmed":
        db.update("companies", m["company_id"], {"next_action": f"Intro call {fmt(start)}"})
        orch.enqueue("crm", company_id=m["company_id"], input={"reason": "meeting"})
    return db.one("SELECT * FROM meetings WHERE id = ?", (meeting_id,))


def ask_to_move(meeting_id: int, new_start: str) -> int:
    """A draft asking the prospect if another time suits. It waits for approval and the booked call stays as it is."""
    from app.agents import replies
    m = db.one("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
    if not m or m["status"] != "confirmed":
        raise SchedulingError("Only a confirmed call can be moved this way")
    company, start = _company(m["company_id"]), parse_iso(new_start)
    problems = violations(start, is_demo=bool(company["is_demo"]), exclude_meeting=meeting_id)
    if problems:
        raise SchedulingError("That time breaks the scheduling rules", problems)
    if db.one("SELECT id FROM drafts WHERE company_id = ? AND status IN ('draft','approved')", (company["id"],)):
        raise SchedulingError("An email to this company is already waiting for you. Send or reject it first")
    old = datetime.fromisoformat(m["start_utc"])
    text = (f"Could we move our call on {old.astimezone(IST).strftime('%a %d %b')}? This time would work on my side:\n\n"
            f"• {fmt(start)}\n\nIf it doesn't suit you, we can keep the time we have.")
    draft_id = replies.create_reply_draft(None, company, None, "move", text=text)
    db.log_event("schedule", "decision", f"Drafted a message asking to move the call to {fmt(start)}; the call has not moved",
                 company_id=company["id"])
    return draft_id


def cancel(meeting_id: int, reason: str = "", actor: str = "schedule") -> dict:
    m = db.one("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
    if not m or m["status"] == "cancelled":
        raise SchedulingError("Meeting not found or already cancelled")
    company = db.one("SELECT * FROM companies WHERE id = ?", (m["company_id"],))
    try:
        if m["external_id"]:
            cal.calendar_of(m).cancel_event(m["external_id"])
    except cal.CalendarError as exc:
        raise SchedulingError(f"Calendar error: {exc}") from exc
    db.update("meetings", meeting_id, {"status": "cancelled", "notes": reason or m["notes"], "updated_at": db.now_iso()})
    db.log_event(actor, "decision", f"Meeting on {fmt(datetime.fromisoformat(m['start_utc']))} cancelled"
                 + (f": {reason}" if reason else ""), company_id=m["company_id"])
    if company["status"] == "meeting_booked" and not company["opted_out"]:
        orch.transition(m["company_id"], "replied", "meeting cancelled", agent=actor, next_action="Re-engage or propose new time")
    orch.enqueue("crm", company_id=m["company_id"], input={"reason": "meeting"})
    return db.one("SELECT * FROM meetings WHERE id = ?", (meeting_id,))


# ---------------------------------------------------------------- parsing proposed times

TIME_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_proposed_time(text: str, reference: datetime | None = None) -> datetime | None:
    """Parse simple proposals like 'Tuesday at 3pm', 'Dec 22 at 11:30am', '2026-12-22 15:00'. Times are IST."""
    ref = (reference or utcnow()).astimezone(IST)
    low = text.lower()
    m_iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})[ t](\d{1,2}):(\d{2})\b", low)
    if m_iso:
        y, mo, d, h, mi = map(int, m_iso.groups())
        try:
            return datetime(y, mo, d, h, mi, tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            return None
    tm = TIME_RE.search(low)
    noon = re.search(r"\b(noon|midday|12 noon)\b", low)
    if not tm and not noon:
        return None
    if not tm:
        hour, minute = 12, 0
    elif tm.group(1):
        hour, minute = int(tm.group(1)), int(tm.group(2) or 0)
        if tm.group(3).lower() == "pm" and hour != 12:
            hour += 12
        if tm.group(3).lower() == "am" and hour == 12:
            hour = 0
    else:
        hour, minute = int(tm.group(4)), int(tm.group(5))
    if not (0 <= hour < 24 and 0 <= minute < 60):
        return None
    day: date | None = None
    md = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", low) or \
        re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", low)
    if md:
        a, b = md.groups()
        mon, dd = (MONTHS[a[:3]], int(b)) if a[:3] in MONTHS else (MONTHS[b[:3]], int(a))
        try:
            day = date(ref.year, mon, dd)
            if day < ref.date():
                day = date(ref.year + 1, mon, dd)
        except ValueError:
            return None
    else:
        for i, name in enumerate(WEEKDAYS):
            if re.search(rf"\b{name}\b|\b{name[:3]}\b", low):
                delta = (i - ref.weekday()) % 7 or 7
                if "next week" in low and delta < 7 and (ref.date() + timedelta(days=delta)).isocalendar()[1] == ref.isocalendar()[1]:
                    delta += 7
                day = ref.date() + timedelta(days=delta)
                break
        if day is None and "tomorrow" in low:
            day = ref.date() + timedelta(days=1)
    if day is None:
        return None
    return datetime.combine(day, time(hour, minute), IST).astimezone(timezone.utc)


# ---------------------------------------------------------------- demo calendar seed

def seed_demo_calendar(days: int = 28) -> int:
    """Fill the demo calendar with recurring busy blocks for the coming weeks (idempotent)."""
    today = utcnow().astimezone(IST).date()
    seeded_until = db.get_setting("demo_calendar_seeded_until")
    start_day = today if not seeded_until else max(today, date.fromisoformat(seeded_until) + timedelta(days=1))
    end_day = today + timedelta(days=days)
    added = 0
    day = start_day
    while day <= end_day:
        wd = day.weekday()
        blocks = []
        if wd in (0, 2, 4):
            blocks.append((time(14, 0), time(15, 0), "Pipeline review"))
        if wd in (1, 3):
            blocks.append((time(11, 0), time(12, 0), "Customer call"))
        if wd < 5:
            blocks.append((time(17, 0), time(17, 30), "Daily wrap-up"))
        for s, e, title in blocks:
            db.insert("calendar_busy", {"start_utc": datetime.combine(day, s, IST).astimezone(timezone.utc).isoformat(),
                                        "end_utc": datetime.combine(day, e, IST).astimezone(timezone.utc).isoformat(),
                                        "title": title})
            added += 1
        day += timedelta(days=1)
    db.set_setting("demo_calendar_seeded_until", end_day.isoformat())
    return added


@orch.register("schedule")
def run(ctx: orch.AgentContext) -> orch.AgentResult:
    """Scheduling work requested by the Reply agent: propose slots, or hold a proposed time."""
    from app.agents import replies
    company = ctx.company()
    if company["opted_out"]:
        return orch.AgentResult(summary="Skipped: opted out")
    action = ctx.input.get("action", "propose")
    message_id = ctx.input.get("message_id")
    is_demo = bool(company["is_demo"])
    meeting_id = ctx.input.get("meeting_id")

    if action in ("book_proposed", "reschedule") and ctx.input.get("start"):
        start = parse_iso(ctx.input["start"])
        problems = ctx.tool("Check proposed time against rules & calendar",
                            lambda: violations(start, is_demo=is_demo, exclude_meeting=meeting_id),
                            lambda p: "ok" if not p else "; ".join(p))
        if not problems:
            if action == "reschedule" and meeting_id:
                m = reschedule(meeting_id, start, actor="schedule")
            else:
                m = book(company["id"], start, tentative=True, actor="schedule")
            replies.create_reply_draft(ctx, company, message_id, "confirm", meeting=m)
            ctx.transition("meeting_pending", "time agreed, confirmation drafted", next_action="Approve confirmation email")
            return orch.AgentResult(summary=f"Held {fmt(start)}", output={"meeting_id": m["id"]})
        slots = propose_slots(3, is_demo=is_demo, after=start - timedelta(days=1), exclude_meeting=meeting_id)
        ctx.log("decision", f"Prospect's time {fmt(start)} rejected: {'; '.join(problems)}. Offering {len(slots)} alternatives")
        replies.create_reply_draft(ctx, company, message_id, "counter", slots=slots, rejected_time=start, problems=problems)
    else:
        slots = ctx.tool("Find free slots", lambda: propose_slots(3, is_demo=is_demo, exclude_meeting=meeting_id),
                         lambda s: ", ".join(x["label"] for x in s) or "none")
        if not slots:
            raise orch.AgentFailure("No free slots in the scheduling horizon", retryable=False)
        replies.create_reply_draft(ctx, company, message_id, "propose", slots=slots)
    ctx.transition("meeting_pending", "times proposed", next_action="Approve reply with proposed times")
    return orch.AgentResult(summary="Proposed times drafted")
