"""Live numbers and proof, all counted from stored records. Nothing here is an estimate unless it says so."""
from __future__ import annotations

import statistics
from datetime import datetime

from app import db
from app import orchestrator as orch
from app.agents import controls, learning


def reply_time() -> dict:
    """How long a reply waits for our answer: the middle value, over every answered reply."""
    waits, open_ = [], {}
    for m in db.q("SELECT company_id, direction, created_at FROM messages ORDER BY id"):
        at = datetime.fromisoformat(m["created_at"])
        if m["direction"] == "in":
            open_.setdefault(m["company_id"], at)
        elif m["company_id"] in open_:
            waits.append((at - open_.pop(m["company_id"])).total_seconds() / 60)
    return {"minutes": round(statistics.median(waits)) if waits else None, "answered": len(waits)}


def live() -> dict:
    count = lambda sql, p=(): db.scalar(sql, p) or 0  # noqa: E731
    from app.agents import replies
    last = db.one("SELECT m.*, c.name AS company, c.is_demo FROM messages m JOIN companies c ON c.id = m.company_id WHERE m.direction = 'in' "
                  "AND m.classification IS NOT NULL ORDER BY m.id DESC LIMIT 1")
    if last:
        last = {k: last[k] for k in ("id", "company_id", "company", "body", "classification", "confidence", "doubt", "engine", "next_action",
                                     "needs_human", "created_at")}
        last["label"] = replies.LABELS.get(last["classification"], last["classification"])
        last["why_words"] = replies.why_words(last["classification"], last["body"])
    fits = db.q("SELECT c.id, c.name, c.icp_score, c.status, ct.name AS contact, ct.title AS contact_title FROM companies c LEFT JOIN contacts ct "
                "ON ct.company_id = c.id AND ct.is_primary = 1 WHERE c.icp_decision = 'qualified' AND c.opted_out = 0 ORDER BY c.updated_at DESC LIMIT 5")
    for f in fits:
        f["status_label"] = orch.STATUS_LABELS.get(f["status"], f["status"])
        ev = db.one("SELECT claim, snippet, source_url FROM evidence WHERE company_id = ? AND kind = 'fact' ORDER BY confidence DESC, id LIMIT 1", (f["id"],))
        f["why"] = ev
    draft = db.one("SELECT d.id, d.kind, d.subject, d.body, c.name AS company FROM drafts d JOIN companies c ON c.id = d.company_id WHERE d.status = 'draft' "
                   "ORDER BY CASE d.kind WHEN 'reply' THEN 0 WHEN 'follow_up' THEN 1 ELSE 2 END, d.created_at LIMIT 1")
    log = db.q("SELECT e.id, e.ts, e.agent, e.kind, e.summary, e.company_id, c.name AS company FROM events e LEFT JOIN companies c ON c.id = e.company_id "
               "WHERE e.kind IN ('decision','approval','gate','learning','error','retry','run') ORDER BY e.id DESC LIMIT 14")
    calls = db.q("SELECT m.id, m.start_utc, m.simulated, m.invited_at, m.video_link, m.booked_by, c.name AS company, c.id AS company_id FROM meetings m "
                 "JOIN companies c ON c.id = m.company_id WHERE m.status = 'confirmed' AND m.end_utc > ? ORDER BY m.start_utc LIMIT 4", (db.now_iso(),))
    d = learning.disagreement_over_time()
    return {"paused": controls.paused(), "counters": {
                "working": count("SELECT COUNT(*) FROM tasks WHERE status IN ('queued','running')"),
                "fit": count("SELECT COUNT(*) FROM companies WHERE icp_decision = 'qualified'"),
                "waiting": count("SELECT COUNT(*) FROM drafts WHERE status IN ('draft','approved')"),
                "sent": count("SELECT COUNT(*) FROM messages WHERE direction = 'out'"),
                "replies": count("SELECT COUNT(*) FROM messages WHERE direction = 'in'"),
                "calls": count("SELECT COUNT(*) FROM meetings WHERE status = 'confirmed'")},
            "reply_time": reply_time(), "fits": fits, "draft": draft, "last_reply": last, "log": log, "calls": calls,
            "disagreement": {"now": d["now"], "points": [p["score"] for p in d["points"]][-20:]}}


# ---------------------------------------------------------------- proof

def _agreement(kind: str) -> dict:
    rows = db.q("SELECT j.agreed, j.answer, j.agent_answer, j.company_id, c.name AS company FROM judgements j JOIN companies c ON c.id = j.company_id "
                "WHERE j.kind = ? ORDER BY j.id DESC", (kind,))
    return {"answered": len(rows), "agreed": sum(r["agreed"] for r in rows), "different": [r for r in rows if not r["agreed"]][:6],
            "left": left(kind)}


_NEXT = {
    "fit": "SELECT {} FROM companies c WHERE c.icp_decision IN ('qualified','disqualified') AND c.icp_score IS NOT NULL AND NOT EXISTS "
           "(SELECT 1 FROM judgements j WHERE j.company_id = c.id AND j.kind = ?) AND NOT EXISTS (SELECT 1 FROM qualifications q WHERE q.company_id = c.id AND q.overridden = 1)",
    "website": "SELECT {} FROM companies c WHERE (c.source = 'finder' OR (c.is_demo = 0 AND EXISTS "
               "(SELECT 1 FROM evidence e WHERE e.company_id = c.id AND e.kind = 'fact'))) AND NOT EXISTS (SELECT 1 FROM judgements j WHERE j.company_id = c.id AND j.kind = ?)",
}


def left(kind: str) -> int:
    """How many companies you have not judged yet."""
    return db.scalar(_NEXT[kind].format("COUNT(*)"), (kind,)) or 0


def next_question(kind: str) -> dict | None:
    """A company to judge, with what you need to decide and without what the agent decided."""
    if kind not in _NEXT:
        raise ValueError("Unknown question")
    c = db.one(_NEXT[kind].format("c.id, c.name, c.domain, c.website, c.product, c.source, c.source_detail, c.funding_stage, c.business_model, c.employees")
               + " ORDER BY c.updated_at DESC, c.id DESC LIMIT 1", (kind,))
    if not c:
        return None
    c["quotes"] = db.q("SELECT claim, snippet, source_url FROM evidence WHERE company_id = ? AND kind = 'fact' ORDER BY confidence DESC, id LIMIT 4", (c["id"],))
    return c


def judge(company_id: int, kind: str, answer: str) -> dict:
    if kind not in _NEXT or answer not in ("yes", "no"):
        raise ValueError("Answer yes or no")
    c = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    if not c:
        raise LookupError("Company not found")
    agent = "yes" if kind == "website" or c["icp_decision"] == "qualified" else "no"
    agreed = int(agent == answer)
    if not db.one("SELECT id FROM judgements WHERE company_id = ? AND kind = ?", (company_id, kind)):
        db.insert("judgements", {"company_id": company_id, "kind": kind, "answer": answer, "agent_answer": agent, "agreed": agreed, "created_at": db.now_iso()})
        if not agreed:
            db.log_event("learning", "learning", "You judged this company differently from the agent" if kind == "fit" else "You marked what the agent read on this website as wrong",
                         company_id=company_id)
    return {"agreed": bool(agreed), "agent": agent, "score": c["icp_score"] if kind == "fit" else None, "name": c["name"]}


GUARDS = [
    ("Drafts stopped by a check before they could go out", "SELECT COUNT(*) FROM events WHERE kind = 'gate' AND summary LIKE 'Stopped%'"),
    ("People who asked to stop, blocked for good", "SELECT COUNT(*) FROM companies WHERE opted_out = 1"),
    ("Doubtful replies brought to you instead of acted on", "SELECT COUNT(*) FROM messages WHERE direction = 'in' AND doubt IS NOT NULL"),
    ("Competitors kept out of the search", "SELECT COUNT(*) FROM articles WHERE outcome = 'rejected' AND (reason LIKE '%competitor%' OR reason LIKE '%competes%')"),
    ("Companies put on hold because their website was not certain", "SELECT COUNT(*) FROM articles WHERE outcome = 'on_hold' AND reason LIKE 'No website%'"),
    ("Claims thrown out because no quote backed them", "SELECT COUNT(*) FROM events WHERE agent = 'research' AND LOWER(summary) LIKE '%discard%'"),
    ("Emails not sent again because delivery was uncertain", "SELECT COUNT(*) FROM events WHERE agent = 'outreach' AND summary LIKE 'Not certain%'"),
    ("Emails sent to your test inbox instead of a real person", "SELECT COUNT(*) FROM messages WHERE delivered_to IS NOT NULL"),
]


def proof() -> dict:
    usage = db.one("SELECT COALESCE(SUM(cost_usd), 0) AS cost, COUNT(*) AS calls, COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens FROM llm_usage") or {}
    booked = db.scalar("SELECT COUNT(*) FROM meetings WHERE status = 'confirmed'") or 0
    return {"website": _agreement("website"), "fit": _agreement("fit"),
            "guards": [{"label": label, "n": db.scalar(sql) or 0} for label, sql in GUARDS],
            "cost": {"total": round(float(usage.get("cost") or 0), 4), "calls": usage.get("calls") or 0, "tokens": usage.get("tokens") or 0, "booked": booked,
                     "per_call": round(float(usage.get("cost") or 0) / booked, 4) if booked and usage.get("calls") else None}}
