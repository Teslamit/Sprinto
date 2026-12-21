"""Reply Intelligence Agent.

Classifies each inbound reply (Claude when configured, keyword rules
otherwise), then picks the next action with deterministic rules:
opt-outs are enforced immediately, negatives close the lead, scheduling
requests go to the Scheduling agent, objections / questions / unclear replies
are routed to the Growth Lead with a suggested response. Every reply the agent
drafts still needs approval before it is sent, and a message is never answered
twice.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta

from app import db
from app import orchestrator as orch
from app.agents import learning
from app.llm import LLMError, get_llm, obj

LABELS = {
    "interested": "Interested", "not_interested": "Not interested", "meeting_requested": "Meeting requested",
    "meeting_proposed": "Meeting time proposed", "reschedule_requested": "Reschedule requested",
    "objection": "Objection", "product_question": "Product question", "out_of_office": "Out of office",
    "unclear": "Unclear", "unsubscribe": "Unsubscribe",
}

RULES: list[tuple[str, str]] = [
    ("unsubscribe", r"\bunsubscribe\b|\bremove (me|my (email|address|details|name))\b|\bstop (emailing|contacting|sending|messaging)\b"
                    r"|\bopt(ed)?[- ]?(me )?out\b|\b(don'?t|do not|never) (email|contact|message) me\b|\btake me off\b"
                    r"|\bmailing list\b|\bno (more|further) emails\b"),
    ("out_of_office", r"\bout of (the )?office\b|\booo\b|\bon (annual |parental |maternity |paternity |sick )?leave\b"
                      r"|\baway (until|from my desk|from the office)\b|\bon (vacation|holiday)\b|\bauto(matic)?[- ]?reply\b"
                      r"|\b(limited|no) access to (my )?e-?mail\b|\b(will|i'?ll) (be )?(return|back)(ing)? on\b"
                      r"|\bcurrently (travell?ing|away)\b"),
    ("not_interested", r"\bnot interested\b|\bno,? thanks\b|\bno thank you\b|\bnot for us\b|\bwe'?re all set\b"
                       r"|\bplease don'?t follow up\b|\b(we'?ll|we will|i'?ll|going to) pass\b|\bpass on this\b"
                       r"|\b(isn'?t|not) (relevant|a fit|a good fit|something we need)\b"),
    ("reschedule_requested", r"\breschedule\b|\bmove (our|the) (call|meeting)\b|\bpush (our|the) (call|meeting)\b"
                             r"|\bcan we do another time\b|\bneed to move\b"),
    # meeting_proposed is decided by the time parser (see rule_classify), not by a pattern.
    ("meeting_requested", r"\b(send|share|suggest) (me |over )?(a few |some )?(times|slots|availability|options)\b"
                          r"|\b(set up|book|schedule|arrange) (a |some )?(call|meeting|time|chat|something)\b"
                          r"|\bhappy to (chat|talk|jump on|connect)\b|\blet'?s (talk|chat|connect|set up)\b"
                          r"|\bwhat (times?|day|slots?) (works?|suits?|is good)\b|\b(your|my) calendar\b|\bgrab (some )?time\b"
                          r"|\bfind (some time|a time|\d+ ?min)|\bopen to a (quick )?(call|chat)\b|\bquick (call|chat)\b"),
    ("objection", r"\balready (use|have|track|work with|working with)\b|\b(working|work) with (vanta|drata|secureframe)\b"
                  r"|\bvanta\b|\bdrata\b|\bsecureframe\b|\bspreadsheets?\b|\b(no|don'?t have( the| any)?|haven'?t got) budget\b"
                  r"|\btoo expensive\b|\bnot (a priority|right now)\b|\bdon'?t (think we |really )?need\b"
                  r"|\b(revisit|circle back|check back|try again|reach out)\b[^.]{0,30}\b(next (quarter|year)|in \w+ months|later)\b"
                  r"|\btiming isn'?t right\b|\bauditor (handles|takes care)\b|\bdon'?t see the need\b"),
    ("product_question", ""),
    ("interested", r"\binterested\b|\bsounds (good|great|relevant|interesting|useful)\b|\btell me more\b|\bkeen\b"
                   r"|\bwould love\b|\btimely\b|\blearn more\b|\bnext steps\b|\bon our radar\b|\bopen to (exploring|learning)\b"
                   r"|\bloop in\b|\bcc'?ing\b|\blooks (interesting|useful|great)\b"),
]
QUESTION = re.compile(r"\b(how|does|do you|what|which|is there|are there|can (sprinto|it|you|we)|integrat|pricing|cost|support)\b")


def normalize(body: str) -> str:
    """Lower-case and straighten typographic quotes (mail clients send ’ for ')."""
    return body.lower().replace("\u2019", "'").replace("\u2018", "'")


def rule_classify(body: str) -> tuple[str, float]:
    from app.agents.scheduling import parse_proposed_time
    low = normalize(body)
    for label, pattern in RULES:
        if label == "meeting_requested" and parse_proposed_time(body):
            return "meeting_proposed", 0.8  # a concrete day + time beats a generic request for times
        if label == "product_question":
            if "?" in body and QUESTION.search(low):
                return label, 0.7
            continue
        if re.search(pattern, low, re.S):
            return label, 0.8 if label not in ("interested",) else 0.7
    return "unclear", 0.4


def parse_return_date(body: str, reference: datetime) -> datetime | None:
    from app.agents.scheduling import parse_proposed_time
    m = re.search(r"until ([^.\n,]+)", body, re.I)
    if not m:
        return None
    parsed = parse_proposed_time(m.group(1) + " 10:00", reference)
    return parsed


SCHEMA = obj({
    "classification": {"type": "string", "enum": list(LABELS.keys())},
    "confidence": {"type": "number"},
    "intent_summary": {"type": "string"},
    "proposed_time_ist": {"type": "string", "description": "ISO 8601 local IST time if the prospect proposed one, else empty"},
    "needs_human": {"type": "boolean"},
    "suggested_reply": {"type": "string"},
})


def _llm_classify(ctx, company, history, body):
    llm = get_llm()
    if not llm.available:
        return None
    convo = "\n\n".join(f"[{m['direction'].upper()} {m['created_at'][:16]}] {m['body']}" for m in history[-6:])
    prompt = (f"Company: {company['name']}. Conversation so far (oldest first):\n{convo}\n\nNew inbound reply:\n{body}\n\n"
              f"Today (IST) is {datetime.now().strftime('%A %Y-%m-%d')}. Classify the reply. Only use 'interested' or "
              "meeting labels for genuine interest. If they proposed a specific time, give it as ISO local IST. "
              "For objections, product questions or unclear replies, suggest a short, honest reply; never invent "
              "Sprinto features, prices or integrations — write [Add answer: ...] where a fact is needed. Use {first} for their name.")
    system = "You triage sales email replies for Sprinto's Growth Lead. Be conservative: when in doubt, use 'unclear'."
    try:
        return ctx.tool(f"Claude ({llm.name}): classify reply", lambda: llm.json(
            system=system, prompt=prompt, schema=SCHEMA, effort="low", max_tokens=1500),
            lambda r: f"{r.get('classification')} ({r.get('confidence')})")
    except LLMError as exc:
        ctx.log("warning", f"LLM classification unavailable ({exc}); using rules")
        return None


# ---------------------------------------------------------------- reply drafts

def _pref(kind: str, default: str) -> str:
    row = db.one("SELECT value FROM preferences WHERE kind = ? AND status = 'active'", (kind,))
    return row["value"].replace("\\n", "\n") if row else default


def prospect_safe_reason(problems: list[str] | None) -> str:
    """Why a proposed time doesn't work, phrased for the prospect. Never reveals calendar event titles."""
    p = " ".join(problems or []).lower()
    if "weekend" in p:
        return "that falls on a weekend"
    if "working hours" in p:
        return "that's outside my working hours (10:00–18:00 IST)"
    if "too soon" in p or "past" in p:
        return "that's a little too soon on my side"
    if "conflicts" in p or "back-to-back" in p:
        return "I already have something booked around then"
    return "that time doesn't work on my side"


def create_reply_draft(ctx, company: dict, message_id: int | None, template: str, *, slots: list[dict] | None = None,
                       meeting: dict | None = None, rejected_time: datetime | None = None, problems: list[str] | None = None,
                       text: str | None = None) -> int | None:
    from app.agents.scheduling import fmt
    if message_id and db.one("SELECT id FROM drafts WHERE in_reply_to = ? AND status NOT IN ('superseded','rejected')",
                             (message_id,)):
        ctx.log("decision", "A response to this message is already drafted — not drafting a duplicate")
        return None
    contact = db.one("SELECT * FROM contacts WHERE company_id = ? AND is_primary = 1", (company["id"],))
    first = (contact or {}).get("first_name") or "there"
    sender = db.get_setting("sender_name", "Alex from Sprinto")
    greeting = _pref("greeting", "Hi {first},")
    sign_off = _pref("sign_off", "Best,\n{sender}")
    if template == "propose":
        middle = ("Thanks for getting back to me. Here are a few 30-minute slots that work on my side:\n\n"
                  + "\n".join(f"• {s['label']}" for s in slots or [])
                  + "\n\nIf none of these suit you, send me a time that does and I'll work around it.")
    elif template == "confirm":
        start = datetime.fromisoformat(meeting["start_utc"])
        middle = (f"Great, {fmt(start)} works. I've held 30 minutes for a short intro: I'll learn how you run "
                  "compliance today and show you how Sprinto would fit. A calendar invite will follow.")
    elif template == "counter":
        middle = (f"Thanks for suggesting {fmt(rejected_time)}. Unfortunately {prospect_safe_reason(problems)}. "
                  "Would one of these suit you instead?\n\n"
                  + "\n".join(f"• {s['label']}" for s in slots or []))
    elif template == "objection":
        middle = text or ("That's fair, and plenty of teams get through a first audit on spreadsheets. Where it tends to "
                          "hurt is keeping evidence current between audits and answering customer security reviews. "
                          "Would a short written overview be useful, with no call needed?")
    elif template == "question":
        middle = text or "Good questions. [Add answer: integrations and pricing details]"
    elif template == "followup":
        middle = text or ""
    else:
        middle = text or "Thanks for your reply. [Add answer]"
    middle = middle.replace("{first}", first)
    body = "\n\n".join([greeting, middle.strip(), sign_off]).replace("{first}", first).replace("{sender}", sender) \
        .replace("{company}", company["name"])
    original = db.one("SELECT subject FROM messages WHERE company_id = ? AND direction = 'out' ORDER BY id LIMIT 1",
                      (company["id"],))
    subject = "Re: " + re.sub(r"^(re:\s*)+", "", (original or {}).get("subject") or f"Sprinto × {company['name']}", flags=re.I)
    now = db.now_iso()
    draft_id = db.insert("drafts", {
        "company_id": company["id"], "contact_id": (contact or {}).get("id"), "kind": "reply" if template != "followup" else "follow_up",
        "status": "draft", "subject": subject, "body": body, "original_subject": subject, "original_body": body,
        "rationale": {"propose": "Prospect asked to talk; offering three rule-compliant slots.",
                      "confirm": "Prospect proposed a valid time; it is held as tentative until you send this.",
                      "counter": "Prospect's time broke the scheduling rules; offering compliant alternatives.",
                      "objection": "Objection: acknowledge, reframe, offer a low-effort next step.",
                      "question": "Product question: needs your answer before sending.",
                      "followup": "No reply yet; short follow-up referencing the original signal."}.get(template, ""),
        "evidence_ids_json": "[]", "confidence": 0.8, "engine": "rules", "preferences_applied_json": "[]",
        "in_reply_to": message_id, "meeting_id": (meeting or {}).get("id"), "created_at": now, "updated_at": now})
    db.insert("draft_versions", {"draft_id": draft_id, "version": 1, "subject": subject, "body": body, "author": "agent",
                                 "note": f"{template} reply", "created_at": now})
    if ctx:
        ctx.log("decision", f"Drafted {template} reply #{draft_id} — waiting for your approval")
    return draft_id


# ---------------------------------------------------------------- inbound handling

def ingest(company_id: int, body: str, subject: str | None = None, simulated: bool = True) -> dict:
    """Record an inbound reply and queue the Reply agent. Duplicate replies are ignored."""
    company = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    if not company:
        raise LookupError("Company not found")
    body = (body or "").strip()
    if not body:
        raise ValueError("Reply body is empty")
    if not db.one("SELECT id FROM messages WHERE company_id = ? AND direction = 'out'", (company_id,)):
        raise ValueError("No outreach has been sent to this company yet")
    h = hashlib.sha256(re.sub(r"\s+", " ", body.lower()).encode()).hexdigest()
    existing = db.one("SELECT id FROM messages WHERE company_id = ? AND direction = 'in' AND body_hash = ?", (company_id, h))
    if existing:
        return {"message_id": existing["id"], "duplicate": True}
    contact = db.one("SELECT * FROM contacts WHERE company_id = ? AND is_primary = 1", (company_id,))
    mid = db.insert("messages", {"company_id": company_id, "contact_id": (contact or {}).get("id"), "direction": "in",
                                 "subject": subject, "body": body, "delivery": "inbound-simulated" if simulated else "inbound",
                                 "body_hash": h, "created_at": db.now_iso()})
    db.log_event("reply", "tool", "Inbound reply received" + (" (simulated)" if simulated else ""), company_id=company_id,
                 detail={"message_id": mid})
    run_id = orch.create_run("pipeline", "reply", {"message_id": mid})
    orch.enqueue("reply", company_id=company_id, run_id=run_id, input={"message_id": mid})
    return {"message_id": mid, "duplicate": False}


def _supersede_open_drafts(company_id: int) -> int:
    rows = db.q("SELECT id FROM drafts WHERE company_id = ? AND status IN ('draft','approved')", (company_id,))
    for r in rows:
        db.update("drafts", r["id"], {"status": "superseded", "approved_hash": None, "updated_at": db.now_iso()})
    return len(rows)


@orch.register("reply")
def run(ctx: orch.AgentContext) -> orch.AgentResult:
    from app.agents import scheduling
    company = ctx.company()
    msg = db.one("SELECT * FROM messages WHERE id = ?", (ctx.input.get("message_id"),))
    if not msg:
        raise orch.AgentFailure("Message not found", retryable=False)
    if msg["classification"]:
        return orch.AgentResult(summary="Already processed")
    history = db.q("SELECT * FROM messages WHERE company_id = ? AND id < ? ORDER BY id", (company["id"], msg["id"]))

    data = _llm_classify(ctx, company, history, msg["body"])
    engine = get_llm().name if data else "rules"
    if data and data.get("classification") in LABELS:
        label, conf = data["classification"], max(0.0, min(1.0, float(data.get("confidence", 0.6))))
        intent = data.get("intent_summary", "")[:300]
        suggested = (data.get("suggested_reply") or "").strip()
    else:
        label, conf = rule_classify(msg["body"])
        intent, suggested, engine = LABELS[label], "", "rules"
    # Deterministic safety net: an explicit opt-out phrase always wins over the model.
    if label != "unsubscribe" and re.search(RULES[0][1], normalize(msg["body"])):
        ctx.log("warning", f"Model said '{label}' but the reply contains an opt-out request; treating as unsubscribe")
        label, conf = "unsubscribe", 0.95

    proposed = None
    if label in ("meeting_proposed", "reschedule_requested"):
        if data and data.get("proposed_time_ist"):
            try:
                proposed = scheduling.parse_iso(data["proposed_time_ist"])
            except scheduling.SchedulingError:
                proposed = None
        proposed = proposed or scheduling.parse_proposed_time(msg["body"], datetime.fromisoformat(msg["created_at"]))
        if label == "meeting_proposed" and not proposed:
            label = "meeting_requested"

    needs_human = label in ("objection", "product_question", "unclear")
    next_action = {
        "unsubscribe": "Opted out — no further contact", "not_interested": "Closed — no follow-up",
        "out_of_office": "Follow up after return", "interested": "Approve reply with proposed times",
        "meeting_requested": "Approve reply with proposed times", "meeting_proposed": "Check time and confirm",
        "reschedule_requested": "Reschedule meeting", "objection": "Review objection response",
        "product_question": "Answer product question", "unclear": "Read reply and decide",
    }[label]
    db.update("messages", msg["id"], {"classification": label, "confidence": conf, "intent": intent,
                                      "next_action": next_action, "needs_human": 1 if needs_human else 0, "engine": engine})
    ctx.log("decision", f"Reply classified as {LABELS[label]} ({int(conf * 100)}%, {engine}) → {next_action}",
            {"classification": label, "proposed": proposed.isoformat() if proposed else None})

    nxt: list[tuple[str, dict]] = [("crm", {"reason": f"reply:{msg['id']}"})]
    if label == "unsubscribe":
        db.execute("UPDATE contacts SET opted_out = 1 WHERE company_id = ?", (company["id"],))
        db.update("companies", company["id"], {"opted_out": 1, "follow_up_due": None})
        closed = _supersede_open_drafts(company["id"])
        for m in db.q("SELECT id FROM meetings WHERE company_id = ? AND status IN ('tentative','confirmed')", (company["id"],)):
            db.update("meetings", m["id"], {"status": "cancelled", "notes": "Prospect opted out", "updated_at": db.now_iso()})
        ctx.transition("opted_out", "prospect asked not to be contacted", next_action=next_action)
        ctx.log("decision", f"Opt-out enforced: all contacts suppressed, {closed} open draft(s) withdrawn")
    elif label == "not_interested":
        _supersede_open_drafts(company["id"])
        db.update("companies", company["id"], {"follow_up_due": None})
        ctx.transition("closed_lost", "prospect not interested", next_action=next_action)
    elif label == "out_of_office":
        back = parse_return_date(msg["body"], datetime.fromisoformat(msg["created_at"]))
        due = (back + timedelta(days=1)) if back else datetime.fromisoformat(msg["created_at"]) + timedelta(days=7)
        db.update("companies", company["id"], {"follow_up_due": due.isoformat()})
        ctx.transition("nurture", "out of office", next_action=f"Follow up after {due.strftime('%d %b')}")
    elif label in ("interested", "meeting_requested"):
        ctx.transition("replied", "positive reply", next_action=next_action)
        nxt.append(("schedule", {"action": "propose", "message_id": msg["id"]}))
    elif label in ("meeting_proposed", "reschedule_requested"):
        ctx.transition("replied", LABELS[label].lower(), next_action=next_action)
        meeting = db.one("SELECT id FROM meetings WHERE company_id = ? AND status IN ('tentative','confirmed') "
                         "ORDER BY id DESC LIMIT 1", (company["id"],))
        payload = {"action": "reschedule" if label == "reschedule_requested" and meeting else "book_proposed",
                   "message_id": msg["id"], "start": proposed.isoformat() if proposed else None,
                   "meeting_id": meeting["id"] if meeting and label == "reschedule_requested" else None}
        if not proposed:
            payload["action"] = "propose"
        nxt.append(("schedule", payload))
    else:
        ctx.transition("replied", LABELS[label].lower(), next_action=next_action)
        template = {"objection": "objection", "product_question": "question"}.get(label, "unclear")
        text = suggested if suggested and label != "unclear" else None
        create_reply_draft(ctx, company, msg["id"], template, text=text)
    db.update("companies", company["id"], {"follow_up_due": None} if label not in ("out_of_office",) else {})
    return orch.AgentResult(summary=f"{LABELS[label]} → {next_action}", output={"classification": label}, next=nxt)
