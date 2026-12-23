"""The live results section: one answer with everything its boxes show, counted from stored records.

It also holds the second reader. Every reply is read twice: once by the Reply agent, which decides what happens next, and
once by a different model that is not told the first answer. The distance between the two is the disagreement score:
0 when they agree, 1 when one sees a yes and the other a no. It never changes what the agent does. It only shows you
which reply deserves your own eyes.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from urllib.parse import urlparse

from app import config, db
from app.agents import contact_rubric, learning, proof, replies
from app.integrations import gmail, google, mailer
from app.llm import LLMError, get_second, obj

# The four answers a salesperson cares about, from a clear yes to a clear no, and where each one sits between the two.
GROUPS = {"interested": "Interested", "more_info": "Needs more info", "hesitant": "Hesitant", "not_interested": "Not interested"}
PLACE = {"interested": 1.0, "more_info": 2 / 3, "hesitant": 1 / 3, "not_interested": 0.0}
GROUP_OF = {"interested": "interested", "meeting_requested": "interested", "meeting_proposed": "interested", "reschedule_requested": "interested",
            "product_question": "more_info", "objection": "hesitant", "out_of_office": "hesitant", "unclear": "hesitant",
            "not_interested": "not_interested", "unsubscribe": "not_interested"}
SET_TO = {"interested": "interested", "more_info": "product_question", "hesitant": "objection", "not_interested": "not_interested"}
REVIEW_LINE = 0.5
BAD_ADDRESS = "does not work"  # how the gate words an address that was checked and refused

WHY = {"interested": "They want to hear more.", "meeting_requested": "They want to talk and ask for times.",
       "meeting_proposed": "They suggest a time to talk.", "reschedule_requested": "They still want to talk, at another time.",
       "product_question": "They ask about the product before deciding anything.", "objection": "They have a doubt or a reason to wait, but the door is open.",
       "out_of_office": "They are away, so this says nothing about interest yet.", "unclear": "It does not say clearly what they want.",
       "not_interested": "They say no.", "unsubscribe": "They ask not to be contacted again."}
QUIET = {"not_interested": "clear no", "unsubscribe": "asked us to stop", "out_of_office": "they are away"}


# ---------------------------------------------------------------- the second reader

CUES: dict[str, list[tuple[float, str]]] = {
    "interested": [(3, r"\b(interested|keen|love to|happy to (chat|talk|connect|meet)|sounds (good|great|interesting|useful|relevant))\b"),
                   (3, r"\b(let'?s|can we|could we|happy to|book|schedule|set up)\b[^.?!\n]{0,30}\b(call|talk|chat|meet|meeting|time|slot)\b"),
                   (2, r"\b(mon|tues|wednes|thurs|fri)day\b|\b\d{1,2}(:\d{2})?\s*(am|pm)\b"), (2, r"\btell me more\b|\bnext steps?\b|\byes\b"), (1, r"\bthanks for (reaching out|writing)\b|\btimely\b"),
                   (3, r"\b(works|suits|fine|perfect|good) (for|with) (me|us)\b|\bsend (me |us |over )?(the|an|a) (calendar )?invit\w+")],
    "more_info": [(3, r"\b(how|what|which|does|do you|is there|are there|can (it|you|sprinto))\b[^.!\n]*\?"), (2, r"\b(pricing|price|cost|integrat\w+|support\w*|feature\w*|customers|references|case stud\w+)\b"),
                  (2, r"\b(send|share)\b[^.\n]{0,30}\b(details|information|info|overview|deck|examples?)\b"), (1, r"\?")],
    "hesitant": [(3, r"\b(already (use|have|work|using|working)|looked at|other tools|vanta|drata|secureframe|spreadsheets?)\b"), (3, r"\b(not (now|yet|right now|a priority)|next (quarter|year)|later|budget|too expensive|busy|timing)\b"),
                 (2, r"\b(but|however|although|not sure|maybe|unless|depends|only if|for now)\b"), (2, r"\b(out of (the )?office|on (annual )?leave|away until)\b")],
    "not_interested": [(4, r"\b(not interested|no,? thank(s| you)|not for us|not relevant|not a (good )?fit|we'?ll pass|don'?t need)\b"), (5, r"\b(unsubscribe|remove (me|us)|stop (emailing|contacting|writing)|do not (contact|email)|don'?t (contact|email))\b"),
                       (2, r"\bplease don'?t\b|\bno need\b")],
}

SCHEMA = obj({k: {"type": "integer", "description": f"0 to 100: how well '{v}' describes the reply"} for k, v in GROUPS.items()})


def _by_words(body: str) -> dict[str, float]:
    """Weighs every sign in the reply, for all four answers at once. The first reader's rules stop at the first match,
    so the two can really disagree."""
    low = replies.normalize(body)
    rest = re.sub("|".join(p for _, p in CUES["not_interested"]), " ", low)  # "not interested" is no sign of interest
    raw = {g: 0.15 + sum(w for w, pattern in cues if re.search(pattern, low if g == "not_interested" else rest, re.S)) for g, cues in CUES.items()}
    if max(raw.values()) < 1:
        raw["hesitant"] += 0.6
    return raw


def _shares(raw: dict) -> dict[str, float] | None:
    vals = {g: max(0.0, float(raw.get(g) or 0)) for g in GROUPS}
    total = sum(vals.values())
    return {g: round(v / total, 3) for g, v in vals.items()} if total else None


def second_read(msg: dict, history: list[dict] | None = None) -> str:
    """Read one reply again, independently, and store how strongly each of the four answers fits."""
    shares, engine, llm = None, "word check", get_second()
    if llm.available:
        before = "\n\n".join(f"[{'US' if m['direction'] == 'out' else 'THEM'}] {m['body']}" for m in (history or [])[-3:])[-4000:]
        try:
            shares = _shares(getattr(llm, "quiet_json", llm.json)(
                system="You read replies to business emails. Say how well each of four descriptions fits the newest reply. Judge only what is written.",
                prompt=f"Earlier emails:\n{before or 'none'}\n\nNewest reply:\n{msg['body'][:4000]}\n\nGive each description 0 to 100.",
                schema=SCHEMA, effort="low", max_tokens=300))
            engine = llm.name if shares else engine
        except (LLMError, TypeError, ValueError):
            shares = None
    db.update("messages", msg["id"], {"second_json": db.dumps(shares or _shares(_by_words(msg["body"]))), "second_engine": engine})
    return engine


def catch_up(limit: int = 4) -> dict:
    rows = db.q("SELECT * FROM messages WHERE direction = 'in' AND classification IS NOT NULL AND second_json IS NULL ORDER BY id DESC LIMIT ?", (limit,))
    for m in rows:
        second_read(m, db.q("SELECT * FROM messages WHERE company_id = ? AND id < ? ORDER BY id", (m["company_id"], m["id"])))
    return {"read": len(rows)}


def score(label: str | None, second: dict | None) -> float | None:
    if not label or not second:
        return None
    at = PLACE[GROUP_OF[label]]
    return round(sum(share * abs(PLACE[g] - at) for g, share in second.items() if g in PLACE), 2)


# ---------------------------------------------------------------- the boxes

SOURCE_NAMES = [(r"linkedin\.com", "LinkedIn"), (r"greenhouse|lever\.co|ashbyhq|workable|/jobs?/.+|/careers?/.+", "job post"), (r"/(careers?|jobs?|join)", "careers page"),
                (r"/(press|newsroom)", "press release"), (r"/(blog|posts?|articles?)", "blog post"), (r"/news", "news"), (r"/pric", "pricing page"),
                (r"/(security|trust|compliance)", "security page"), (r"/(customers?|case)", "customers page"), (r"/(about|company|team)", "about page"), (r"/(docs|help)", "docs")]
SAY = {"hiring": "hiring for security or compliance", "security_review": "buyers ask for security proof", "enterprise": "sells to large companies",
       "expansion": "growing into new markets", "hiring_sales": "hiring enterprise sales", "funding": "recently raised money"}
ORDER = ["audit_prep", "hiring", "security_review", "enterprise", "expansion", "hiring_sales", "compliance", "funding"]


def source_name(url: str) -> str:
    u = urlparse(url)
    rest = f"{u.netloc}{u.path}".lower()
    return next((name for pattern, name in SOURCE_NAMES if re.search(pattern, rest)), "website")


def _why(company: dict, facts: list[dict], article: dict | None) -> tuple[str, list[dict]]:
    """One line on why it fits, and the pages that say so. Only what research stored is used."""
    kind = company["business_model"] if (company["business_model"] or "").startswith("B2B") else None
    known = [company["funding_stage"], kind, f"{company['employees']} staff" if company["employees"] else None]
    parts, links = [", ".join(k for k in known if k)], {}
    best = {}
    for f in sorted(facts, key=lambda f: -(f["confidence"] or 0)):
        best.setdefault(f["category"], f)
    for cat in ORDER:
        f = best.get(cat)
        if not f or len([p for p in parts if p]) >= 3 or (cat == "funding" and company["funding_stage"]):
            continue
        parts.append({"audit_prep": f["claim"].replace("Certification in progress: ", "working towards "), "compliance": f["claim"].replace("Mentions ", "already names ")}.get(cat) or SAY[cat])
        if f["source_url"]:
            links.setdefault(source_name(f["source_url"]), {"url": f["source_url"], "quote": (f["snippet"] or "")[:200]})
    if article and article["link"]:
        links = {"funding news": {"url": article["link"], "quote": article["headline"]}, **links}
    if not links and facts and facts[0]["source_url"]:
        links["website"] = {"url": facts[0]["source_url"], "quote": (facts[0]["snippet"] or "")[:200]}
    text = ", ".join(p for p in parts if p) or company["product"] or "Passed your rules"
    return text[0].upper() + text[1:], [{"name": n, **v} for n, v in list(links.items())[:3]]


def _marks(rows) -> tuple[str, list]:
    ids = sorted({i for i in rows if i})
    return ",".join("?" * len(ids)) or "NULL", ids


def _fits() -> tuple[list[dict], int]:
    total = db.scalar("SELECT COUNT(*) FROM companies WHERE icp_decision = 'qualified' AND opted_out = 0") or 0
    rows = db.q("SELECT c.id, c.name, c.product, c.business_model, c.funding_stage, c.employees, c.icp_score, c.is_demo, c.status, c.next_action, ct.name AS contact, ct.title, ct.email, "
                "ct.email_status, ct.address_confirmed_at, ct.source, ct.score_json, (SELECT MAX(d.id) FROM drafts d WHERE d.company_id = c.id AND d.status IN ('draft','approved')) AS draft_id, "
                "(SELECT MAX(m.id) FROM messages m WHERE m.company_id = c.id) AS talked, EXISTS (SELECT 1 FROM tasks t WHERE t.company_id = c.id AND t.agent IN ('contacts','personalize') AND t.status IN ('queued','running')) AS busy FROM companies c LEFT JOIN contacts ct ON ct.company_id = c.id AND ct.is_primary = 1 "
                "WHERE c.icp_decision = 'qualified' AND c.opted_out = 0 "
                "ORDER BY c.is_demo, CASE WHEN ct.email IS NULL THEN 1 ELSE 0 END, CASE WHEN (SELECT MAX(m.id) FROM messages m WHERE m.company_id = c.id) IS NULL THEN 1 ELSE 0 END, "
                "c.icp_score DESC, c.id LIMIT 8")
    marks, ids = _marks(r["id"] for r in rows)
    facts: dict[int, list] = {}
    for e in db.q(f"SELECT company_id, category, claim, snippet, source_url, confidence FROM evidence WHERE kind = 'fact' AND company_id IN ({marks}) ORDER BY id", ids):
        facts.setdefault(e["company_id"], []).append(e)
    news = {a["company_id"]: a for a in db.q(f"SELECT company_id, link, headline FROM articles WHERE company_id IN ({marks}) ORDER BY id DESC", ids)}
    for r in rows:
        r["why"], r["sources"] = _why(r, facts.get(r["id"], []), news.get(r["id"]))
        status = (r["email_status"] or "").replace("demo-", "")
        points = contact_rubric.of_saved(r, r["employees"]) if r["contact"] else None
        r["points"] = points and {"total": points["total"], "why": points["why"]}
        r["demo"] = bool(r["is_demo"]) or (r["email"] or "").lower().endswith(".example")
        r["address"] = None if not r["email"] else "demo" if r["demo"] else "invalid" if status == "invalid" else "verified" if status == "verified" else "confirmed" if r["address_confirmed_at"] else "unverified"
        # it fits, but others in its batch scored higher. Until the whole batch is scored, nobody knows that yet
        state, step = r.pop("status"), r.pop("next_action") or ""
        r["looking"] = bool(r.pop("busy")) or state in ("finding_contact", "drafting")
        r["pending"] = state == "qualified" and step == "Waiting for the shortlist"
        r["outside"] = state == "qualified" and not (r["email"] or r["looking"] or r["pending"])
        for k in ("email_status", "address_confirmed_at", "source", "score_json", "product", "business_model", "funding_stage", "employees", "is_demo"):
            r.pop(k)
    return rows, total


def reply_times() -> dict:
    """From a reply arriving to the agent's answer being written, on average. Your own reading time is not the agent's."""
    rows = db.q("SELECT m.id, m.created_at AS asked, MIN(d.created_at) AS answered FROM messages m JOIN drafts d ON d.in_reply_to = m.id "
                "WHERE m.direction = 'in' GROUP BY m.id, m.created_at")
    waits = [max(0.0, (datetime.fromisoformat(r["answered"]) - datetime.fromisoformat(r["asked"])).total_seconds()) for r in rows]
    return {"seconds": round(sum(waits) / len(waits), 1) if waits else None, "answers": len(waits)}


def _conversations() -> list[dict]:
    rows = db.q("SELECT c.id, c.name, c.is_demo, c.opted_out, x.n, x.last_id, ct.name AS contact FROM companies c "
                "JOIN (SELECT company_id, COUNT(*) AS n, MAX(id) AS last_id FROM messages GROUP BY company_id) x ON x.company_id = c.id "
                "LEFT JOIN contacts ct ON ct.company_id = c.id AND ct.is_primary = 1 ORDER BY x.last_id DESC LIMIT 40")
    last = {m["company_id"]: m for m in db.q("SELECT m.company_id, m.classification FROM messages m JOIN (SELECT company_id, MAX(id) AS id FROM messages "
                                             "WHERE direction = 'in' GROUP BY company_id) x ON x.id = m.id")}
    for r in rows:
        m = last.get(r["id"])
        r["replied"], r["group"] = bool(m), GROUP_OF.get(m["classification"]) if m and m["classification"] else None
    return rows


def _chain(company_id: int) -> tuple[list[dict], dict | None]:
    msgs = db.q("SELECT id, direction, subject, body, delivery, delivered_to, classification, confidence, intent, engine, doubt, why, second_json, second_engine, "
                "created_at, needs_human FROM messages WHERE company_id = ? ORDER BY id", (company_id,))
    company = db.one("SELECT opted_out FROM companies WHERE id = ?", (company_id,))
    last = next((m for m in reversed(msgs) if m["direction"] == "in"), None)
    chain = [{k: m[k] for k in ("id", "direction", "subject", "body", "created_at")} | {"practice": "simulated" in (m["delivery"] or "")} for m in msgs]
    if not last:
        return chain, None
    label = last["classification"]
    if not label:
        return chain, {"message_id": last["id"], "waiting": True}
    second = db.loads(last["second_json"], None)
    said = (last["intent"] or "").strip()
    reason = said if said and said != replies.LABELS.get(label) else WHY[label]
    booked = db.one("SELECT id FROM meetings WHERE company_id = ? AND status = 'confirmed' AND end_utc > ?", (company_id, db.now_iso()))
    locked = ("They asked not to be contacted, so this stays closed" if company and company["opted_out"] else "It is already answered, so the reading is final" if last["id"] != msgs[-1]["id"]
              else "A call is already booked" if booked else None)
    return chain, {"message_id": last["id"], "waiting": False, "group": GROUP_OF[label], "exact": replies.LABELS[label], "reason": reason, "confidence": last["confidence"], "doubt": last["doubt"],
                   "words": last["why"] or replies.why_words(label, last["body"]), "by": last["engine"], "locked": locked, "score": score(label, second),
                   "second": max(second, key=second.get) if second else None, "second_by": last["second_engine"]}


def _answer_about(draft: dict) -> str:
    if draft["meeting_id"]:
        return "to confirm the call"
    return {"interested": "with free times", "meeting_requested": "with free times", "meeting_proposed": "with other free times", "reschedule_requested": "with other free times",
            "product_question": "with an answer to their question", "objection": "with an answer to their doubt"}.get(draft["about"] or "", "")


def _log() -> list[dict]:
    """What the agent did, from the records of what happened rather than from a separate story about it."""
    out: list[dict] = []
    firsts: list[dict] = []
    for m in db.q("SELECT m.id, m.company_id, m.direction, m.delivery, m.classification, m.created_at, m.read_at, c.name AS company, d.kind, d.meeting_id, "
                  "q.classification AS about, (SELECT COUNT(*) FROM drafts a WHERE a.in_reply_to = m.id) AS answers FROM messages m JOIN companies c ON c.id = m.company_id "
                  "LEFT JOIN drafts d ON d.id = m.draft_id LEFT JOIN messages q ON q.id = d.in_reply_to ORDER BY m.id DESC LIMIT 60"):
        practice = "simulated" in (m["delivery"] or "")
        line = {"at": m["created_at"], "company_id": m["company_id"], "practice": practice, "strong": None, "n": m["id"]}
        if m["direction"] == "out" and m["kind"] == "initial":
            group = firsts[-1] if firsts else None
            if group and group["practice"] == practice and datetime.fromisoformat(group["first"]) - datetime.fromisoformat(m["created_at"]) <= timedelta(minutes=10):
                group.update(first=m["created_at"], names=group["names"] + [m["company"]], company_id=None)
            else:
                firsts.append({**line, "first": m["created_at"], "names": [m["company"]]})
                out.append(firsts[-1])
        elif m["direction"] == "out":
            out.append({**line, "text": f"Replied to {m['company']} {_answer_about(m)}".strip() if m["kind"] == "reply" else f"Sent a follow-up to {m['company']}"})
        elif m["classification"]:
            at, label = m["read_at"] or m["created_at"], GROUPS[GROUP_OF[m["classification"]]]
            out.append({**line, "at": at, "text": f"Read {m['company']} reply: {label}" + (", wrote an answer for you to check" if m["answers"] else "")})
            if m["classification"] in QUIET and not m["answers"]:
                out.append({**line, "at": at, "n": m["id"] + 0.5, "strong": "Deliberately did not reply", "text": f"to {m['company']} ({QUIET[m['classification']]})"})
        else:
            out.append({**line, "text": f"Reply from {m['company']} arrived, reading it now"})
    for f in firsts:
        names = f.pop("names")
        f.pop("first")
        f["text"] = f"Sent first email to {names[0]}" if len(names) == 1 else f"Sent first email to {len(names)} companies"
    for m in db.q("SELECT m.id, m.company_id, m.invited_at, m.simulated, c.name AS company, ct.name AS contact FROM meetings m JOIN companies c ON c.id = m.company_id "
                  "LEFT JOIN contacts ct ON ct.id = m.contact_id WHERE m.invited_at IS NOT NULL ORDER BY m.id DESC LIMIT 10"):
        out.append({"at": m["invited_at"], "company_id": m["company_id"], "practice": bool(m["simulated"]), "strong": None, "n": 0,
                    "text": f"Sent invite to {m['contact']} ({m['company']})" if m["contact"] else f"Sent invite to {m['company']}"})
    for m in db.q("SELECT m.id, m.company_id, m.created_at, m.simulated, c.name AS company FROM meetings m JOIN companies c ON c.id = m.company_id "
                  "WHERE m.invited_at IS NULL AND m.status = 'confirmed' ORDER BY m.id DESC LIMIT 10"):
        out.append({"at": m["created_at"], "company_id": m["company_id"], "practice": bool(m["simulated"]), "strong": None, "n": 0, "text": f"Put the call with {m['company']} on the calendar"})
    out.sort(key=lambda x: (x["at"], x["n"]), reverse=True)
    return out[:20]


def _meetings() -> list[dict]:
    rows = db.q("SELECT m.id, m.company_id, m.start_utc, m.end_utc, m.status, m.simulated, m.invited_at, c.name AS company, ct.name AS contact FROM meetings m "
                "JOIN companies c ON c.id = m.company_id LEFT JOIN contacts ct ON ct.id = m.contact_id WHERE m.status IN ('confirmed','tentative') ORDER BY m.start_utc DESC LIMIT 12")
    for r in rows:
        r["invite"] = "sent" if r["invited_at"] else "held" if r["status"] == "tentative" else "practice" if r["simulated"] else "not_sent"
    return rows


def _disagreement() -> dict:
    points = []
    for m in db.q("SELECT m.id, m.company_id, m.classification, m.second_json, m.second_engine, c.name AS company FROM messages m JOIN companies c ON c.id = m.company_id "
                  "WHERE m.direction = 'in' AND m.classification IS NOT NULL ORDER BY m.id"):
        second = db.loads(m["second_json"], None)
        s = score(m["classification"], second)
        if s is not None:
            points.append({"n": len(points) + 1, "message_id": m["id"], "company_id": m["company_id"], "company": m["company"], "score": s, "first": GROUPS[GROUP_OF[m["classification"]]],
                           "second": GROUPS[max(second, key=second.get)], "by": m["second_engine"]})
    average = round(sum(p["score"] for p in points) / len(points), 2) if points else None
    return {"average": average, "replies": len(points), "line": REVIEW_LINE, "points": points[-20:],
            "missing": db.scalar("SELECT COUNT(*) FROM messages WHERE direction = 'in' AND classification IS NOT NULL AND second_json IS NULL") or 0}


def _your_edits() -> dict:
    """How far each approved email moved from the agent's draft to your version: 0 = sent as written, 100 = all rewritten."""
    rows = db.q("SELECT d.id, d.company_id, d.disagreement, d.approved_at, c.name AS company FROM drafts d JOIN companies c ON c.id = d.company_id "
                "WHERE d.approved_at IS NOT NULL ORDER BY d.approved_at, d.id")
    points = []
    for r in rows:
        s = r["disagreement"]
        if s is None:  # approved before Sprinto kept the number: measured now from the two texts it did keep
            s = learning.disagreement(db.one("SELECT subject, original_subject, body, original_body FROM drafts WHERE id = ?", (r["id"],)))
        points.append({"n": len(points) + 1, "draft_id": r["id"], "company_id": r["company_id"], "company": r["company"], "score": s})
    scores, k = [p["score"] for p in points], min(5, len(points) // 2)
    mean = lambda part: round(sum(part) / len(part)) if part else None  # noqa: E731
    return {"average": mean(scores), "emails": len(points), "points": points[-20:], "span": k, "first": mean(scores[:k]), "last": mean(scores[-k:]) if k else None}


def _evidence() -> dict:
    """The four proofs, counted from the records: your own judgements, what the gate stopped, and what the AI used."""
    judged = {r["kind"]: r for r in db.q("SELECT kind, COUNT(*) AS answered, SUM(agreed) AS agreed FROM judgements GROUP BY kind")}
    both = {k: {"answered": int(judged[k]["answered"]) if k in judged else 0, "agreed": int(judged[k]["agreed"] or 0) if k in judged else 0,
                "left": proof.left(k)} for k in ("website", "fit")}
    # pressing send twice on the same email is one stop, not two
    stops = db.q("SELECT e.company_id, e.summary, MAX(e.id) AS id, c.name AS company FROM events e LEFT JOIN companies c ON c.id = e.company_id "
                 "WHERE e.kind = 'gate' AND (e.summary LIKE 'Stopped%' OR e.summary LIKE 'Blocked%') GROUP BY e.company_id, e.summary, c.name ORDER BY MAX(e.id) DESC")
    seen, kept = set(), []
    for s in stops:
        what = re.sub(r"^(Stopped|Blocked) \w+ ", "", s["summary"])
        if what not in seen:
            seen.add(what)
            kept.append({"company_id": s["company_id"], "company": s["company"], "why": what.split(": ", 1)[-1]})
    used = db.one("SELECT COUNT(*) AS calls, COALESCE(SUM(cost_usd), 0) AS usd FROM llm_usage")
    booked = db.scalar("SELECT COUNT(*) FROM meetings WHERE status = 'confirmed'") or 0
    rupees = float(used["usd"]) * config.RUPEES_PER_DOLLAR
    return {**both, "target": 20, "guards": {"stopped": len(kept), "bad_address": sum(BAD_ADDRESS in k["why"] for k in kept), "latest": kept[0] if kept else None, "booked": booked},
            "cost": {"calls": used["calls"], "rupees": round(rupees, 2), "each": round(rupees / booked, 2) if booked else None, "booked": booked, "rate": config.RUPEES_PER_DOLLAR}}


def sender() -> dict:
    s = config.settings
    how = "gmail" if gmail.sending() else "smtp" if s.smtp_enabled else "practice"
    return {"name": db.get_setting("sender_name", "Alex from Sprinto"), "how": how, "live": mailer.live(),
            "address": google.state().get("address") if how == "gmail" else s.smtp_from if how == "smtp" else None, "to": config.FIXED_RECIPIENT}


def board(company_id: int | None = None) -> dict:
    count = lambda sql: db.scalar(sql) or 0  # noqa: E731
    fits, total = _fits()
    talks = _conversations()
    chosen = next((t for t in talks if t["id"] == company_id), None) or next((t for t in talks if t["replied"]), None) or (talks[0] if talks else None)
    chain, reading = _chain(chosen["id"]) if chosen else ([], None)
    queue = db.q("SELECT d.id, d.company_id, d.kind, d.status, d.subject, d.updated_at, c.name AS company FROM drafts d JOIN companies c ON c.id = d.company_id "
                 "WHERE d.status IN ('draft','approved') ORDER BY CASE d.kind WHEN 'reply' THEN 0 WHEN 'follow_up' THEN 1 ELSE 2 END, c.is_demo, c.icp_score DESC, d.id LIMIT 100")
    return {"sender": sender(), "groups": GROUPS, "set_to": SET_TO, "fits": fits, "fits_total": total, "queue": queue,
            "counters": {"sent": count("SELECT COUNT(*) FROM messages WHERE direction = 'out'"), "replies": count("SELECT COUNT(*) FROM messages WHERE direction = 'in'"),
                         "meetings": count("SELECT COUNT(*) FROM meetings WHERE status = 'confirmed'"), "reply_time": reply_times(),
                         "practice_sent": count("SELECT COUNT(*) FROM messages WHERE direction = 'out' AND delivery = 'simulated'")},
            "conversations": talks, "chosen": chosen, "chain": chain, "reading": reading, "log": _log(), "meetings": _meetings(), "disagreement": _disagreement(),
            "edits": _your_edits(), "evidence": _evidence()}
