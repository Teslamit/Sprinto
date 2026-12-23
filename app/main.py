"""HTTP API and static frontend for the Sprinto AI Growth Agent."""
from __future__ import annotations

import hashlib
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import auth, config, db, demo_data, pages, problems
from app import orchestrator as orch
from app.agents import booking, contact_rubric, controls, evals, personalization, proof, results, rubric_evals
from app.agents import approval, contacts, discovery, draft_checks, finder, moves, followups, learning, qualification, replies, scheduling
from app.agents.approval import ApprovalError
from app.agents.scheduling import SchedulingError
from app.integrations import calendar as cal
from app.integrations import crm as crm_adapter
from app.integrations import gmail, google, mailbox, mailer
from app.llm import get_llm

STATIC = Path(__file__).resolve().parent.parent / "static"
_worker: orch.Worker | None = None


def startup() -> None:
    global _worker
    db.init()
    scheduling.seed_demo_calendar()
    if config.FIXED_RECIPIENT:
        personalization.name_waiting()
    if not config.settings.disable_worker and _worker is None:
        _worker = orch.Worker(config.settings.worker_threads)
        _worker.start()


def shutdown() -> None:
    global _worker
    if _worker:
        _worker.stop()
        _worker = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    startup()
    yield
    shutdown()


app = FastAPI(title="Sprinto AI Growth Agent", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def no_cache_frontend(request, call_next):
    path = request.url.path
    if not auth.allowed(path, request.cookies.get(auth.COOKIE)):
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Please sign in", "sign_in": True}, status_code=401)
        return RedirectResponse("/login", status_code=303)
    # A page on another site must never be able to press a button here with your session.
    site = request.headers.get("sec-fetch-site")
    if request.method not in ("GET", "HEAD", "OPTIONS") and site == "cross-site" and not path.startswith("/book/"):
        return JSONResponse({"detail": "Refused: this request came from another website"}, status_code=403)
    if path.startswith("/api/"):
        booking.note_origin(request.url.scheme, request.headers.get("host", ""))
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    if path.startswith("/static/") and request.query_params.get("v"):
        # The page stamps every asset with ?v=<mtime>, so a versioned URL never changes content.
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    elif path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"  # live data: never reuse a stale answer (browser or CDN)
    return response


@app.exception_handler(ApprovalError)
async def _approval_error(_, exc: ApprovalError):
    return JSONResponse({"detail": str(exc), "checks": exc.checks}, status_code=exc.status)


@app.exception_handler(SchedulingError)
async def _sched_error(_, exc: SchedulingError):
    return JSONResponse({"detail": str(exc), "violations": exc.violations, "alternatives": exc.alternatives},
                        status_code=409)


@app.exception_handler(orch.TransitionError)
async def _transition_error(_, exc: orch.TransitionError):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(LookupError)
async def _not_found(_, exc: LookupError):
    if isinstance(exc, (KeyError, IndexError)):  # programming errors, not missing records
        return JSONResponse({"detail": "Internal error"}, status_code=500)
    return JSONResponse({"detail": str(exc).strip("'")}, status_code=404)


@app.exception_handler(problems.ServicePaused)
async def _service_paused(_, exc: problems.ServicePaused):
    return JSONResponse({"detail": f"{problems.NAMES.get(exc.service, exc.service)} is not working right now. It is tried again by itself"}, status_code=503)


@app.exception_handler(ValueError)
async def _bad_value(_, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=422)


# ---------------------------------------------------------------- helpers

# List endpoints build their rows in a few batched queries rather than one query per row: with a shared hosted
# database every query is a network round trip, so 140 companies must not mean 140 extra queries.

def _in(ids) -> tuple[str, list]:
    ids = list(dict.fromkeys(i for i in ids if i is not None))
    return (",".join("?" for _ in ids) or "NULL"), ids


# Evidence that says "why now" (a timing signal), strongest first. Only facts quoted from a page count.
WHY_NOW = ("funding", "audit_prep", "hiring_sales", "expansion", "security_review", "hiring", "compliance")


def _why_now(ids: list) -> dict[int, dict]:
    marks, ids = _in(ids)
    best: dict[int, dict] = {}
    rank = {k: i for i, k in enumerate(WHY_NOW)}
    for e in db.q(f"SELECT company_id, category, claim, source_url, observed_at, origin FROM evidence WHERE kind = 'fact' "
                  f"AND company_id IN ({marks}) AND category IN ({','.join('?' for _ in WHY_NOW)})", [*ids, *WHY_NOW]):
        cur = best.get(e["company_id"])
        if cur is None or rank[e["category"]] < rank[cur["category"]]:
            best[e["company_id"]] = e
    return best


def _company_rows(rows: list[dict]) -> list[dict]:
    marks, ids = _in(c["id"] for c in rows)
    contacts = {r["company_id"]: {k: r[k] for k in ("id", "name", "title", "email", "email_status")} for r in db.q(
        f"SELECT company_id, id, name, title, email, email_status FROM contacts WHERE is_primary = 1 AND company_id IN ({marks})", ids)}
    why = _why_now(ids)
    return [{**c, "status_label": orch.STATUS_LABELS.get(c["status"], c["status"]), "contact": contacts.get(c["id"]),
             "why_now": why.get(c["id"])} for c in rows]


def _company_row(c: dict) -> dict:
    return _company_rows([c])[0]


def _draft_rows(rows: list[dict], *, full: bool = False, viewing: bool = False) -> list[dict]:
    cm, cids = _in(d["company_id"] for d in rows)
    companies = {c["id"]: c for c in db.q(f"SELECT id, name, domain, status, icp_score, is_demo FROM companies WHERE id IN ({cm})", cids)}
    km, kids = _in(d["contact_id"] for d in rows)
    contacts = {c["id"]: c for c in db.q(f"SELECT * FROM contacts WHERE id IN ({km})", kids)}
    ev_ids = {d["id"]: (db.loads(d["evidence_ids_json"], []) or []) for d in rows}
    em, eids = _in(i for ids in ev_ids.values() for i in ids)
    evidence = {e["id"]: e for e in db.q(f"SELECT * FROM evidence WHERE id IN ({em})", eids)}
    prefs = learning.active_preferences()
    return [{**d, "company": companies.get(d["company_id"]), "contact": contacts.get(d["contact_id"]),
             "evidence": [evidence[i] for i in ev_ids[d["id"]] if i in evidence],
             "preferences_applied": db.loads(d["preferences_applied_json"], []),
             "checks": draft_checks.check(d, companies.get(d["company_id"]), contacts.get(d["contact_id"]), prefs=prefs, full=full, viewing=viewing)
             if d["status"] in ("draft", "approved") else [],
             "edited": d["body"].strip() != d["original_body"].strip() or d["subject"].strip() != d["original_subject"].strip()}
            for d in rows]


def _draft_row(d: dict) -> dict:
    return _draft_rows([d])[0]


def _run_row(r: dict) -> dict:
    counts = {row["status"]: row["n"] for row in db.q("SELECT status, COUNT(*) n FROM tasks WHERE run_id = ? GROUP BY status", (r["id"],))}
    total = sum(counts.values())
    done = sum(v for k, v in counts.items() if k in ("succeeded", "failed", "cancelled"))
    companies = db.q("SELECT DISTINCT c.id, c.name, c.domain, c.status FROM tasks t JOIN companies c ON c.id = t.company_id "
                     "WHERE t.run_id = ? ORDER BY c.id", (r["id"],))
    for c in companies:
        c["status_label"] = orch.STATUS_LABELS.get(c["status"], c["status"])
    summary = db.loads(r["summary_json"], {})
    listed = r["source"] == "finder" and (bool((summary or {}).get("known")) or bool(db.scalar("SELECT COUNT(*) FROM articles WHERE run_id = ?", (r["id"],))))
    return {**r, "summary": summary, "has_report": listed, "tasks": counts, "total": total, "done": done,
            "progress": round(done / total, 2) if total else 1.0, "companies": companies}


# ---------------------------------------------------------------- overview

@app.get("/api/overview")
def overview():
    week_ago, now = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(), db.now_iso()
    minutes = sum(orch.MINUTES_SAVED.get(r["agent"], 0) * r["n"] for r in
                  db.q("SELECT agent, COUNT(*) n FROM tasks WHERE status = 'succeeded' GROUP BY agent"))
    asked = {
        "discovered": "SELECT COUNT(*) FROM companies",
        "researched": "SELECT COUNT(*) FROM companies WHERE business_model IS NOT NULL",
        "qualified": "SELECT COUNT(*) FROM companies WHERE icp_decision = 'qualified'",
        "contacts": "SELECT COUNT(DISTINCT company_id) FROM contacts",
        # one definition everywhere: an email you still have to read, approve or send
        "awaiting_approval": "SELECT COUNT(*) FROM drafts WHERE status IN ('draft','approved')",
        "waiting_first": "SELECT COUNT(*) FROM drafts WHERE status IN ('draft','approved') AND kind = 'initial'",
        "pending_replies": "SELECT COUNT(*) FROM drafts WHERE status IN ('draft','approved') AND kind = 'reply'",
        "sent": "SELECT COUNT(*) FROM messages WHERE direction = 'out'",
        "replies": "SELECT COUNT(*) FROM messages WHERE direction = 'in'",
        "interested": ("SELECT COUNT(DISTINCT company_id) FROM messages WHERE direction = 'in' AND classification IN "
                            "('interested','meeting_requested','meeting_proposed','reschedule_requested')"),
        "meetings": "SELECT COUNT(*) FROM meetings WHERE status = 'confirmed'",
        # outreach counted per company, so the step-to-step rates compare like with like
        "reached": "SELECT COUNT(DISTINCT company_id) FROM messages WHERE direction = 'out'",
        "replied_companies": "SELECT COUNT(DISTINCT company_id) FROM messages WHERE direction = 'in'",
        "meeting_companies": "SELECT COUNT(DISTINCT company_id) FROM meetings WHERE status = 'confirmed'",
        "failed_tasks": "SELECT COUNT(*) FROM tasks WHERE status = 'failed'",
        "succeeded": "SELECT COUNT(*) FROM tasks WHERE status = 'succeeded'",
        "active_tasks": "SELECT COUNT(*) FROM tasks WHERE status IN ('queued','running')",
        "decisions": "SELECT COUNT(*) FROM companies WHERE status IN ('failed','needs_review','contact_missing','rejected','cancelled')",
    }
    # what moved in the last seven days, counted per company like the totals beside it
    asked_week = {
        "found": ("SELECT COUNT(*) FROM companies WHERE created_at >= ?", (week_ago,)),
        "qualified": ("SELECT COUNT(DISTINCT q.company_id) FROM qualifications q JOIN companies c ON c.id = q.company_id "
                           "WHERE q.decision = 'qualified' AND c.icp_decision = 'qualified' AND q.created_at >= ?", (week_ago,)),
        "emailed": ("SELECT COUNT(*) FROM (SELECT company_id, MIN(created_at) t FROM messages WHERE direction = 'out' GROUP BY company_id) f WHERE t >= ?", (week_ago,)),
        "replied": ("SELECT COUNT(*) FROM (SELECT company_id, MIN(created_at) t FROM messages WHERE direction = 'in' GROUP BY company_id) f WHERE t >= ?", (week_ago,)),
        "meetings": ("SELECT COUNT(DISTINCT company_id) FROM meetings WHERE status = 'confirmed' AND created_at >= ?", (week_ago,)),
    }
    got = db.counts({**asked, **{f"week_{k}": v for k, v in asked_week.items()}})
    metrics, week = {k: got[k] for k in asked}, {k: got[f"week_{k}"] for k in asked_week}
    succeeded, failed = metrics.pop("succeeded"), metrics["failed_tasks"]
    metrics |= {"minutes_saved": minutes, "success_rate": round(succeeded / (succeeded + failed), 3) if succeeded + failed else None}
    calls = db.q("SELECT m.id, m.company_id, m.start_utc, m.end_utc, m.status, m.simulated, c.name AS company, c.is_demo, ct.name AS contact_name "
                 "FROM meetings m JOIN companies c ON c.id = m.company_id LEFT JOIN contacts ct ON ct.id = m.contact_id "
                 "WHERE m.status = 'confirmed' AND m.end_utc > ? ORDER BY m.start_utc LIMIT 3", (now,))
    funnel = [{"key": k, "label": l, "value": metrics[k]} for k, l in (
        ("discovered", "Discovered"), ("researched", "Researched"), ("qualified", "Qualified"), ("contacts", "Contact found"),
        # every stage counts companies (not messages), so it matches the outreach strip beside it
        ("reached", "Emailed"), ("replied_companies", "Replied"), ("meeting_companies", "Meeting booked"))]
    # Replies first (a prospect is waiting), then follow-ups, then first emails.
    pending = _draft_rows(db.q(
        "SELECT * FROM drafts WHERE status IN ('draft','approved') ORDER BY CASE kind WHEN 'reply' THEN 0 WHEN 'follow_up' THEN 1 "
        "ELSE 2 END, created_at LIMIT 12"))
    drafted = {d["company_id"] for d in db.q("SELECT company_id FROM drafts WHERE status IN ('draft','approved')")}
    attention = _company_rows([c for c in db.q(
        "SELECT * FROM companies WHERE status IN ('failed','needs_review','contact_missing','rejected','cancelled','follow_up_due','replied') "
        "ORDER BY updated_at DESC LIMIT 60") if c["id"] not in drafted])
    activity = db.q("SELECT e.*, c.name AS company FROM events e LEFT JOIN companies c ON c.id = e.company_id "
                    "WHERE e.kind IN ('decision','approval','gate','learning','error','run') ORDER BY e.id DESC LIMIT 12")
    sources = [{"source": r["source"], "n": r["n"]} for r in db.q(
        "SELECT source, COUNT(*) n FROM companies GROUP BY source ORDER BY n DESC")]
    pick = lambda sql: [dict(r) for r in db.q(sql)]  # noqa: E731
    groups = {
        "waiting": pick("SELECT c.id, c.name FROM companies c JOIN drafts d ON d.company_id = c.id "
                        "WHERE d.status IN ('draft','approved') GROUP BY c.id, c.name, c.updated_at ORDER BY c.updated_at DESC"),
        "qualified": pick("SELECT id, name FROM companies WHERE icp_decision = 'qualified' ORDER BY icp_score DESC"),
        "meetings": pick("SELECT c.id, c.name FROM companies c JOIN meetings m ON m.company_id = c.id "
                         "WHERE m.status = 'confirmed' GROUP BY c.id, c.name ORDER BY MIN(m.start_utc)"),
    }
    # Furthest stage each company reached: 0 found, 1 fit checked and passed, 2 first email sent, 3 replied, 4 meeting.
    reached = {r["company_id"] for r in db.q("SELECT DISTINCT company_id FROM messages WHERE direction = 'out'")}
    replied = {r["company_id"] for r in db.q("SELECT DISTINCT company_id FROM messages WHERE direction = 'in'")}
    booked = {r["company_id"] for r in db.q("SELECT DISTINCT company_id FROM meetings WHERE status = 'confirmed'")}
    flow = []
    for c in db.q("SELECT id, name, status, icp_decision, opted_out, is_demo FROM companies ORDER BY id LIMIT 400"):
        cid = c["id"]
        stage = 4 if cid in booked else 3 if cid in replied else 2 if cid in reached else 1 if c["icp_decision"] == "qualified" else 0
        dropped = bool(c["opted_out"]) or c["status"] in ("disqualified", "closed_lost") or (
            stage == 0 and c["icp_decision"] == "disqualified")
        flow.append({"id": cid, "name": c["name"], "stage": stage, "dropped": dropped, "status": c["status"],
                     "status_label": orch.STATUS_LABELS.get(c["status"], c["status"]), "is_demo": c["is_demo"],
                     "waiting": cid in drafted})
    health = [{k: it[k] for k in ("key", "name", "status", "mode")} for it in _integration_items()]
    suggested = db.scalar("SELECT COUNT(*) FROM preferences WHERE status = 'suggested'") or 0
    return {"metrics": metrics, "funnel": funnel, "attention": attention, "pending_drafts": pending, "activity": activity,
            "sources": sources, "groups": groups, "flow": flow, "health": health, "suggested_rules": suggested,
            "problems": problems.listing(), "paused": controls.paused(), "week": week, "calls": calls, "agent_labels": orch.AGENT_LABELS}


@app.get("/api/trust")
def trust():
    """How often the Growth Lead accepts each kind of draft as written. Shown beside the approval setting so any
    future autonomy is earned from evidence; today every email still needs an explicit approval."""
    out = []
    for kind, label in (("initial", "First emails"), ("follow_up", "Follow-ups"), ("reply", "Replies")):
        rows = db.q("SELECT status, subject, original_subject, body, original_body, approved_at FROM drafts "
                    "WHERE kind = ? AND status IN ('approved','sent','rejected')", (kind,))
        approved = [r for r in rows if r["approved_at"]]
        unedited = [r for r in approved if r["body"].strip() == (r["original_body"] or "").strip()
                    and r["subject"].strip() == (r["original_subject"] or "").strip()]
        rejected = [r for r in rows if r["status"] == "rejected"]
        reviewed = len(approved) + len(rejected)
        out.append({"kind": kind, "label": label, "reviewed": reviewed, "approved": len(approved),
                    "unedited": len(unedited), "rejected": len(rejected),
                    "accept_rate": round(len(unedited) / reviewed, 3) if reviewed else None,
                    "reject_rate": round(len(rejected) / reviewed, 3) if reviewed else None})
    return {"kinds": out, "approval": "always", "target_accept": 0.85, "max_reject": 0.05}


@app.get("/api/meta")
def meta():
    n = db.counts({
        "demo_companies": "SELECT COUNT(*) FROM companies WHERE is_demo = 1",
        "awaiting_approval": "SELECT COUNT(*) FROM drafts WHERE status IN ('draft','approved')",
        "needs_attention": "SELECT COUNT(*) FROM messages WHERE direction='in' AND needs_human = 1 "
            "AND company_id IN (SELECT id FROM companies WHERE status = 'replied')",
        "active_tasks": "SELECT COUNT(*) FROM tasks WHERE status IN ('queued','running')",
        "companies": "SELECT COUNT(*) FROM companies",
        "problems": "SELECT COUNT(*) FROM service_problems WHERE resolved_at IS NULL",
        "pending_replies": "SELECT COUNT(*) FROM drafts WHERE status = 'draft' AND kind = 'reply'",
        "needs_fixing": "SELECT COUNT(*) FROM companies WHERE status IN "
            "('failed','needs_review','contact_missing','cancelled')",
        "finder_running": "SELECT COUNT(*) FROM runs WHERE source = 'finder' AND status = 'running'",
    })
    ctl = controls.get()
    return {"llm": {"available": get_llm().available, "model": get_llm().name},
            "demo_companies": n["demo_companies"],
            "awaiting_approval": n["awaiting_approval"],
            "needs_attention": n["needs_attention"],
            "active_tasks": n["active_tasks"],
            "status_labels": orch.STATUS_LABELS, "agent_labels": orch.AGENT_LABELS,
            "sender_name": db.get_setting("sender_name", "Alex from Sprinto"), "asset_version": asset_version(),
            "companies": n["companies"],
            "icp_threshold": qualification.get_rubric().get("threshold", 65),
            "hunter_live": bool(config.settings.hunter_api_key), "paused": controls.paused(), "sign_in": auth.enabled(),
            "reads_mail": mailbox.configured(), "mail_every": mailbox.every(), "sends_to": config.FIXED_RECIPIENT, "sends_mail": mailer.live(),
            "test_inbox": ctl["test_inbox"] if ctl["test_inbox_on"] else None,
            "problems": n["problems"],
            "serverless": config.settings.serverless,
            "finder_running": bool(n["finder_running"]),
            "pending_replies": n["pending_replies"],
            "needs_fixing": n["needs_fixing"]}


# ---------------------------------------------------------------- discovery

class ImportBody(BaseModel):
    urls: list[str] = Field(default_factory=list)
    text: str | None = None


@app.post("/api/discovery/import")
def import_urls(body: ImportBody):
    values = list(body.urls)
    if body.text:
        values += [v for line in body.text.replace(",", "\n").splitlines() for v in [line.strip()] if v]
    if not values:
        raise HTTPException(422, "Enter at least one company website")
    if len(values) > 500:
        raise HTTPException(422, "Import at most 500 companies at a time")
    return discovery.import_entries([{"value": v} for v in values], "manual", "Manual entry")


@app.post("/api/discovery/csv")
async def import_csv(file: UploadFile = File(...)):
    content = await file.read()
    if len(content) > 2_000_000:
        raise HTTPException(413, "CSV is larger than 2 MB")
    entries = discovery.parse_csv(content)
    if len(entries) > 500:
        raise HTTPException(422, "Import at most 500 companies at a time")
    return discovery.import_entries(entries, "csv", file.filename or "upload.csv")


@app.post("/api/discovery/demo")
def import_demo():
    return discovery.import_demo()


class FindBody(BaseModel):
    limit: int = Field(10, ge=1, le=finder.MAX_KEEP)


@app.get("/api/discovery/find/plan")
def find_plan():
    """What a search would do right now: the rubric it follows, the searches it would run, and which sources are usable."""
    rubric = qualification.get_rubric()
    return {"threshold": rubric["threshold"], "stages": finder.target_stages(rubric), "queries": finder.build_queries(rubric),
            "criteria": [{"label": c["label"], "weight": c["weight"], "required": bool(c.get("required"))}
                         for c in rubric["criteria"] if c.get("weight", 0) > 0],
            "sources": finder.SOURCES, "max_keep": finder.MAX_KEEP}


@app.post("/api/discovery/find")
def find_start(body: FindBody):
    if db.scalar("SELECT COUNT(*) FROM runs WHERE source = 'finder' AND status = 'running'"):
        raise HTTPException(409, "A company search is already running. Wait for it to finish or cancel it from the run list.")
    return {"run_id": finder.start(body.limit)}


@app.get("/api/discovery/find/latest")
def find_latest():
    row = db.one("SELECT id FROM runs WHERE source = 'finder' ORDER BY id DESC LIMIT 1")
    return finder.results(row["id"]) if row else None


@app.get("/api/discovery/find/reports")
def find_reports(limit: int = Query(8, ge=1, le=30)):
    """The last searches, each with what happened to every company it read about."""
    return [finder.report(r["id"]) for r in db.q("SELECT id FROM runs WHERE source = 'finder' ORDER BY id DESC LIMIT ?", (limit,))]


@app.get("/api/discovery/find/{run_id}/report")
def find_report(run_id: int):
    return finder.report(run_id)


@app.get("/api/discovery/find/{run_id}")
def find_results(run_id: int):
    try:
        return finder.results(run_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


class FeedBody(BaseModel):
    feed: Literal["google_news", "techcrunch"]
    query: str | None = None


@app.post("/api/discovery/feeds")
def fetch_feed(body: FeedBody):
    try:
        return discovery.fetch_feed(body.feed, body.query)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/discovery/feeds")
def list_feeds():
    return [{"key": k, "label": v["label"], "default_query": v.get("default_query")} for k, v in discovery.RSS_FEEDS.items()]


@app.get("/api/discovery/candidates")
def candidates(status: str = "new"):
    return db.q("SELECT * FROM discovery_candidates WHERE status = ? ORDER BY id DESC LIMIT 100", (status,))


class CandidateAdd(BaseModel):
    domain: str


@app.post("/api/discovery/candidates/{cid}/add")
def add_candidate(cid: int, body: CandidateAdd):
    cand = db.one("SELECT * FROM discovery_candidates WHERE id = ?", (cid,))
    if not cand:
        raise LookupError("Candidate not found")
    result = discovery.import_entries([{"value": body.domain, "name": cand["name"] or ""}], "news",
                                      f"{cand['source']}: {cand['headline']}")
    if result["invalid"]:
        raise HTTPException(422, result["invalid"][0]["reason"])
    company_id = (result["created"] or [{}])[0].get("company_id") or (result["duplicates"] or [{}])[0].get("company_id")
    db.update("discovery_candidates", cid, {"status": "added", "company_id": company_id})
    return result


class DismissBody(BaseModel):
    reason: str = ""


@app.post("/api/discovery/candidates/{cid}/dismiss")
def dismiss_candidate(cid: int, body: DismissBody | None = None):
    cand = db.one("SELECT name, headline FROM discovery_candidates WHERE id = ?", (cid,))
    if not cand:
        raise HTTPException(404, "That headline no longer exists")
    db.update("discovery_candidates", cid, {"status": "dismissed"})
    reason = (body.reason if body else "").strip()[:120]
    if reason:
        db.log_event("discovery", "decision", f"Headline dismissed ({reason}): {cand['name'] or cand['headline'][:60]}")
    return {"ok": True}


@app.post("/api/discovery/candidates/{cid}/restore")
def restore_candidate(cid: int):
    """Undo a dismissal: the headline returns to the review list."""
    row = db.one("SELECT status FROM discovery_candidates WHERE id = ?", (cid,))
    if not row:
        raise HTTPException(404, "That headline no longer exists")
    if row["status"] != "dismissed":
        raise HTTPException(409, f"Only a dismissed headline can be restored; this one is {row['status']}")
    db.update("discovery_candidates", cid, {"status": "new"})
    return {"ok": True}


# ---------------------------------------------------------------- runs & tasks

@app.get("/api/runs")
def runs(limit: int = 20):
    return [_run_row(r) for r in db.q("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]


@app.get("/api/runs/{run_id}")
def run_detail(run_id: int):
    r = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
    if not r:
        raise LookupError("Run not found")
    return _run_row(r)


@app.post("/api/runs/{run_id}/cancel")
def cancel_run(run_id: int):
    return orch.cancel_run(run_id)


@app.get("/api/tasks")
def tasks(status: str | None = None, limit: int = 100):
    sql = "SELECT t.*, c.name AS company FROM tasks t LEFT JOIN companies c ON c.id = t.company_id"
    params: list[Any] = []
    if status:
        sql += " WHERE t.status = ?"
        params.append(status)
    return db.q(sql + " ORDER BY t.id DESC LIMIT ?", (*params, limit))


@app.get("/api/tasks/{task_id}/trace")
def task_trace(task_id: int):
    t = db.one("SELECT t.*, c.name AS company FROM tasks t LEFT JOIN companies c ON c.id = t.company_id WHERE t.id = ?",
               (task_id,))
    if not t:
        raise LookupError("Task not found")
    events = db.q("SELECT id, ts, agent, kind, summary FROM events WHERE task_id = ? ORDER BY id", (task_id,))
    later = db.q("SELECT id, status, attempts, created_at FROM tasks WHERE company_id = ? AND agent = ? AND id > ? "
                 "ORDER BY id LIMIT 5", (t["company_id"], t["agent"], task_id)) if t["company_id"] else []
    earlier = db.q("SELECT id, status, attempts, created_at FROM tasks WHERE company_id = ? AND agent = ? AND id < ? "
                   "ORDER BY id DESC LIMIT 5", (t["company_id"], t["agent"], task_id)) if t["company_id"] else []
    return {"task": t, "events": events, "retried_by": later, "retry_of": earlier}


@app.post("/api/tasks/{task_id}/retry")
def retry_task(task_id: int):
    return {"task_id": orch.retry_task(task_id)}


# ---------------------------------------------------------------- companies

SORTS = {"recent": "COALESCE(last_activity_at, updated_at) DESC", "score": "icp_score IS NULL, icp_score DESC",
         "name": "LOWER(name)", "status": "status"}


@app.get("/api/companies")
def companies(q: str | None = None, status: str | None = None, decision: str | None = None,
              sort: str = "recent", demo: bool | None = None, moves_too: bool = Query(False, alias="moves")):
    sql, params = "SELECT * FROM companies WHERE 1=1", []
    if q:
        sql += " AND (name LIKE ? OR domain LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if status:
        sql += f" AND status IN ({','.join('?' for _ in status.split(','))})"
        params += status.split(",")
    if decision:
        sql += " AND icp_decision = ?"
        params.append(decision)
    if demo is not None:
        sql += " AND is_demo = ?"
        params.append(1 if demo else 0)
    sql += f" ORDER BY {SORTS.get(sort, SORTS['recent'])}"
    rows = _company_rows(db.q(sql, params))
    if moves_too:
        extra = moves.for_companies(rows)
        rows = [{**c, **extra[c["id"]]} for c in rows]
    return rows


@app.get("/api/board")
def board():
    """The board's columns and the places a card can be sent. Which moves a company allows comes with each company."""
    return {"columns": [{"key": k, "label": label, "statuses": list(s)} for k, label, s in moves.COLUMNS],
            "targets": [{"key": k, "label": label} for k, label in moves.TARGETS]}


class MoveBody(BaseModel):
    to: str
    note: str = ""
    check_back: str | None = None
    cancel_meeting: bool = False


@app.post("/api/companies/{cid}/move")
def move_company(cid: int, body: MoveBody):
    return moves.move(cid, body.to, note=body.note.strip()[:300], check_back=body.check_back, cancel_meeting=body.cancel_meeting)


@app.post("/api/companies/{cid}/undo-not-a-fit")
def undo_not_a_fit(cid: int):
    return moves.undo_not_a_fit(cid)


@app.get("/api/companies/{cid}")
def company_detail(cid: int):
    c = db.one("SELECT * FROM companies WHERE id = ?", (cid,))
    if not c:
        raise LookupError("Company not found")
    qual = db.one("SELECT * FROM qualifications WHERE company_id = ? ORDER BY id DESC LIMIT 1", (cid,))
    if qual:
        qual = {**qual, "criteria": db.loads(qual["criteria_json"], []), "missing": db.loads(qual["missing_json"], [])}
    evidence = db.q("SELECT * FROM evidence WHERE company_id = ? ORDER BY kind, category, id", (cid,))
    for e in evidence:
        e["basis"] = db.loads(e.pop("basis_json"), [])
    return {
        "company": {**_company_row(c), **moves.for_companies([c])[cid]}, "qualification": qual, "evidence": evidence,
        "contacts": [{**x, "score": contact_rubric.of_saved(x, c["employees"])} for x in db.q("SELECT * FROM contacts WHERE company_id = ? ORDER BY is_primary DESC, rank_score DESC", (cid,))],
        "drafts": _draft_rows(db.q("SELECT * FROM drafts WHERE company_id = ? AND status != 'superseded' ORDER BY id DESC", (cid,))),
        "messages": db.q("SELECT * FROM messages WHERE company_id = ? ORDER BY id", (cid,)),
        "meetings": db.q("SELECT * FROM meetings WHERE company_id = ? ORDER BY start_utc", (cid,)),
        "events": db.q("SELECT * FROM events WHERE company_id = ? ORDER BY id DESC LIMIT 200", (cid,)),
        "tasks": db.q("SELECT * FROM tasks WHERE company_id = ? ORDER BY id DESC LIMIT 50", (cid,)),
        "crm": db.q("SELECT * FROM crm_syncs WHERE company_id = ? ORDER BY id DESC LIMIT 10", (cid,)),
        "crm_record": __import__("app.agents.crm", fromlist=["snapshot"]).snapshot(cid),
    }


class RerunBody(BaseModel):
    stage: Literal["research", "qualify", "contacts", "personalize"] | None = None


@app.post("/api/companies/{cid}/resume")
def resume(cid: int, body: RerunBody):
    return {"task_id": orch.resume_company(cid, body.stage)}


class OverrideBody(BaseModel):
    decision: Literal["qualified", "disqualified"]
    note: str = ""


@app.post("/api/companies/{cid}/override")
def override(cid: int, body: OverrideBody):
    qualification.override(cid, body.decision, body.note)
    return {"ok": True}


class ContactBody(BaseModel):
    name: str
    title: str = ""
    email: str
    profile_url: str | None = None


@app.post("/api/companies/{cid}/contacts")
def add_contact(cid: int, body: ContactBody):
    return {"contact_id": contacts.add_manual(cid, body.name, body.title, body.email, body.profile_url)}


@app.post("/api/contacts/{contact_id}/primary")
def primary_contact(contact_id: int):
    contacts.set_primary(contact_id)
    return {"ok": True}


class ReplyBody(BaseModel):
    body: str
    subject: str | None = None


@app.post("/api/companies/{cid}/replies")
def inbound_reply(cid: int, body: ReplyBody):
    result = replies.ingest(cid, body.body, body.subject, simulated=True)
    if result["duplicate"]:
        return JSONResponse({"detail": "Duplicate reply ignored — this message was already received",
                             **result}, status_code=409)
    return result


@app.post("/api/companies/{cid}/follow-up")
def follow_up(cid: int):
    return {"draft_id": followups.draft_follow_up(cid)}


@app.post("/api/companies/{cid}/crm-sync")
def crm_sync(cid: int):
    return {"task_id": orch.enqueue("crm", company_id=cid, input={"reason": "manual"})}


@app.get("/api/demo/reply-templates")
def reply_templates():
    from datetime import timedelta
    nxt = scheduling.propose_slots(1)
    proposed = scheduling.fmt(datetime.fromisoformat(nxt[0]["start"])).replace(" IST", " IST") if nxt else "Tuesday at 3pm"
    back = (datetime.now(timezone.utc) + timedelta(days=5)).astimezone(scheduling.IST).strftime("%b %d")
    return [{**t, "body": t["body"].replace("{proposed}", proposed.replace(",", " at")).replace("{return_date}", back)}
            for t in demo_data.REPLY_TEMPLATES]


# ---------------------------------------------------------------- drafts / approval

@app.get("/api/drafts")
def drafts(status: str = "draft"):
    statuses = status.split(",")
    rows = db.q(f"SELECT * FROM drafts WHERE status IN ({','.join('?' for _ in statuses)}) ORDER BY "
                "CASE kind WHEN 'reply' THEN 0 WHEN 'follow_up' THEN 1 ELSE 2 END, created_at", statuses)
    return _draft_rows(rows)


@app.get("/api/drafts/{draft_id}")
def draft_detail(draft_id: int):
    d = db.one("SELECT * FROM drafts WHERE id = ?", (draft_id,))
    if not d:
        raise LookupError("Draft not found")
    out = _draft_rows([d], full=True, viewing=True)[0]
    out["versions"] = db.q("SELECT * FROM draft_versions WHERE draft_id = ? ORDER BY version", (draft_id,))
    qual = db.one("SELECT score, decision, rationale, criteria_json FROM qualifications WHERE company_id = ? ORDER BY id DESC LIMIT 1",
                  (d["company_id"],))
    out["qualification"] = {**qual, "criteria": db.loads(qual.pop("criteria_json"), [])} if qual else None
    out["inbound"] = db.one("SELECT * FROM messages WHERE id = ?", (d["in_reply_to"],)) if d["in_reply_to"] else None
    out["meeting"] = db.one("SELECT * FROM meetings WHERE id = ?", (d["meeting_id"],)) if d["meeting_id"] else None
    return out


class DraftEdit(BaseModel):
    subject: str
    body: str


@app.put("/api/drafts/{draft_id}")
def save_draft(draft_id: int, body: DraftEdit):
    return _draft_row(approval.save_edit(draft_id, body.subject, body.body))


class ApproveBody(BaseModel):
    subject: str | None = None
    body: str | None = None
    send: bool = False
    reason: str | None = None  # why it was changed; the agent learns from it


@app.post("/api/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, body: ApproveBody):
    d = approval.approve(draft_id, body.subject, body.body, body.reason)
    if not body.send:
        return {"draft": _draft_row(d)}
    sent = approval.send(draft_id, just_approved=True)
    return {"draft": _draft_row(sent["draft"]), "delivery": sent["delivery"]}


@app.post("/api/drafts/{draft_id}/stopped")
def note_stop(draft_id: int):
    return approval.record_stop(draft_id)


class RejectBody(BaseModel):
    reason: str = ""


class EditReason(BaseModel):
    reason: str


@app.post("/api/drafts/{draft_id}/edit-reason")
def edit_reason(draft_id: int, body: EditReason):
    """Why the Growth Lead changed this email, kept beside both versions."""
    if not db.one("SELECT id FROM drafts WHERE id = ?", (draft_id,)):
        raise LookupError("Draft not found")
    db.update("drafts", draft_id, {"edit_reason": body.reason.strip()[:300] or None})
    return {"ok": True}


class WentOut(BaseModel):
    was_sent: bool


@app.post("/api/drafts/{draft_id}/delivery")
def resolve_delivery(draft_id: int, body: WentOut):
    """The mail server never confirmed this email. The Growth Lead says whether it went out."""
    out = approval.resolve_unconfirmed(draft_id, body.was_sent)
    return {"draft": _draft_row(out["draft"]), "delivery": out["delivery"]}


@app.post("/api/drafts/{draft_id}/reject")
def reject_draft(draft_id: int, body: RejectBody):
    return _draft_row(approval.reject(draft_id, body.reason))


@app.post("/api/drafts/{draft_id}/restore")
def restore_draft(draft_id: int):
    """Undo a rejection (the Undo button on the confirmation)."""
    return _draft_row(approval.restore(draft_id))


class RegenerateBody(BaseModel):
    instruction: Literal["shorter", "stronger", "warmer", "formal"] | None = None


@app.post("/api/drafts/{draft_id}/regenerate")
def regenerate_draft(draft_id: int, body: RegenerateBody):
    return {"task_id": approval.regenerate(draft_id, body.instruction)}


class FixBody(BaseModel):
    kind: Literal["times", "private", "name", "rule", "claims", "length"]


@app.post("/api/drafts/{draft_id}/fix")
def fix_draft(draft_id: int, body: FixBody):
    """Repair one finding on a waiting email. It never approves anything."""
    return _draft_rows([draft_checks.apply_fix(draft_id, body.kind)], full=True, viewing=True)[0]


@app.post("/api/drafts/apply-rules")
def apply_rules_to_waiting():
    """Bring first emails written before a rule in line with it. Each one still waits for its own approval."""
    ids = sorted({i for hits in draft_checks.waiting_matches().values() for i in hits})
    for i in ids:
        draft_checks.apply_fix(i, "rule")
    return {"changed": len(ids)}


@app.post("/api/contacts/{contact_id}/confirm-address")
def confirm_contact_address(contact_id: int):
    return approval.confirm_address(contact_id)


@app.post("/api/drafts/{draft_id}/send")
def send_draft(draft_id: int):
    out = approval.send(draft_id)
    return {"draft": _draft_row(out["draft"]), "delivery": out["delivery"]}


# ---------------------------------------------------------------- inbox

@app.get("/api/inbox")
def inbox(filter: str = "all"):
    rows = db.q("SELECT c.*, (SELECT MAX(id) FROM messages m WHERE m.company_id = c.id) AS last_msg "
                "FROM companies c WHERE EXISTS (SELECT 1 FROM messages m WHERE m.company_id = c.id) ORDER BY last_msg DESC")
    out, prefs = [], learning.active_preferences()
    # everything the page needs in a fixed number of questions, however many conversations there are
    marks, ids = _in(c["id"] for c in rows)
    by_company = lambda items: {i: [x for x in items if x["company_id"] == i] for i in ids}  # noqa: E731
    all_msgs = by_company(db.q(f"SELECT * FROM messages WHERE company_id IN ({marks}) ORDER BY id", ids))
    waiting = db.q("SELECT id, company_id, kind, subject, body, original_subject, original_body, status, meeting_id, contact_id, created_at "
                   f"FROM drafts WHERE company_id IN ({marks}) AND status IN ('draft','approved') AND kind != 'initial' ORDER BY id", ids)
    all_pending = by_company(waiting)
    mm, mids = _in(p["meeting_id"] for p in waiting)
    calls = {m["id"]: m for m in db.q(f"SELECT id, start_utc, status, simulated FROM meetings WHERE id IN ({mm})", mids)}
    km, kids = _in(p["contact_id"] for p in waiting)
    people = {k["id"]: k for k in db.q(f"SELECT * FROM contacts WHERE id IN ({km})", kids)}
    shown = {c["id"]: c for c in _company_rows(rows)}
    for c in rows:
        msgs = all_msgs[c["id"]]
        last_in = next((m for m in reversed(msgs) if m["direction"] == "in"), None)
        pending = all_pending[c["id"]]
        for p in pending:
            p["meeting"] = calls.get(p["meeting_id"])
            p["checks"] = draft_checks.check(p, c, people.get(p["contact_id"]), prefs=prefs, full=True, viewing=True)
        if last_in:
            last_in = {**last_in, "why_words": replies.why_words(last_in["classification"], last_in["body"]),
                       "can_relabel": last_in["id"] == msgs[-1]["id"] and not c["opted_out"]}
        item = {"company": shown[c["id"]], "messages": msgs, "last_inbound": last_in, "pending_drafts": pending}
        if filter == "needs_action" and not (pending or (last_in and last_in["needs_human"] and c["status"] == "replied")
                                             or c["status"] == "follow_up_due"):
            continue
        if filter == "replied" and not last_in:
            continue
        if filter == "awaiting" and last_in:
            continue
        out.append(item)
    return out


class LabelBody(BaseModel):
    label: str


@app.post("/api/messages/{message_id}/label")
def relabel(message_id: int, body: LabelBody):
    return replies.relabel(message_id, body.label)


# ---------------------------------------------------------------- live, proof, reading tests, problems

@app.get("/api/live")
def live():
    return proof.live()


@app.get("/api/results")
def live_results(company: int | None = None):
    """Everything the live results section shows, in one answer."""
    return results.board(company)


@app.post("/api/results/second-read")
def second_reads():
    """Have the second model read replies that came in before it existed, a few at a time."""
    return results.catch_up()


@app.get("/api/proof")
def proof_numbers():
    return proof.proof()


@app.get("/api/proof/next")
def proof_next(kind: Literal["fit", "website"]):
    return {"question": proof.next_question(kind)}


class Judgement(BaseModel):
    company_id: int
    kind: Literal["fit", "website"]
    answer: Literal["yes", "no"]


@app.post("/api/proof/judge")
def proof_judge(body: Judgement):
    return proof.judge(body.company_id, body.kind, body.answer)


@app.get("/api/evals")
def evals_state():
    return evals.overview()


@app.get("/api/evals/rubrics")
def evals_rubrics():
    return rubric_evals.run()


@app.post("/api/evals/run")
def evals_run():
    return evals.run()


class ReadingRules(BaseModel):
    phrases: list[dict] = Field(default_factory=list)
    notes: str = ""


@app.put("/api/evals/rules")
def evals_rules(body: ReadingRules):
    return replies.save_reading_rules(body.phrases, body.notes)


@app.post("/api/companies/{cid}/restart-practice")
def restart_practice(cid: int):
    return evals.restart_demo(cid)


@app.get("/api/problems")
def problem_list():
    return problems.listing()


@app.post("/api/problems/{pid}/try-now")
def problem_try(pid: int):
    return problems.try_now(pid)


class PauseBody(BaseModel):
    paused: bool


@app.post("/api/controls/pause")
def pause_agent(body: PauseBody):
    controls.pause() if body.paused else controls.resume()
    return {"paused": controls.paused()}


# ---------------------------------------------------------------- meetings

@app.get("/api/meetings")
def meetings():
    rows = db.q("SELECT m.*, c.name AS company, c.domain, c.is_demo, ct.name AS contact_name, ct.title AS contact_title, "
                "ct.email AS contact_email FROM meetings m JOIN companies c ON c.id = m.company_id "
                "LEFT JOIN contacts ct ON ct.id = m.contact_id ORDER BY m.start_utc")
    for r in rows:
        r["label"] = scheduling.fmt(datetime.fromisoformat(r["start_utc"]))
    adapter = cal.get_calendar()
    return {"meetings": rows, "rules": scheduling.rules(), "calendar": {"provider": adapter.name, "label": adapter.label,
                                                                        "simulated": adapter.simulated}}


@app.get("/api/meetings/slots")
def slots(company_id: int | None = None, n: int = Query(5, le=10)):
    is_demo = True
    if company_id:
        c = db.one("SELECT is_demo FROM companies WHERE id = ?", (company_id,))
        is_demo = bool(c and c["is_demo"])
    return scheduling.propose_slots(n, is_demo=is_demo)


@app.get("/api/meetings/free")
def free_times(company_id: int | None = None, days: int = Query(8, ge=1, le=10)):
    c = db.one("SELECT is_demo FROM companies WHERE id = ?", (company_id,)) if company_id else None
    return scheduling.free_days(days, is_demo=bool(c["is_demo"]) if c else True)


@app.get("/api/calendar/busy")
def busy(days: int = 7):
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    adapter = cal.get_calendar()
    try:
        blocks = cal.recent_busy(adapter, now, now + timedelta(days=days))
    except cal.CalendarError as exc:  # the page still opens; the Integrations page says what to do
        problems.record("calendar", exc.kind if exc.kind in problems.KINDS else "unexpected", str(exc), "schedule")
        blocks = []
    if not adapter.simulated:  # Sprinto's own calls are drawn as calls, not as busy time
        ours = {datetime.fromisoformat(m["start_utc"]) for m in db.q("SELECT start_utc FROM meetings WHERE status IN ('confirmed','tentative') AND simulated = 0")}
        blocks = [b for b in blocks if b[0] not in ours or b[1] - b[0] != scheduling.DURATION]
    return [{"start": s.isoformat(), "end": e.isoformat(), "title": t, "label": scheduling.fmt(s)} for s, e, t in blocks]


class SlotBody(BaseModel):
    start: str
    company_id: int | None = None
    meeting_id: int | None = None  # moving this one: its own slot does not count as taken


@app.post("/api/meetings/validate")
def validate_slot(body: SlotBody):
    start = scheduling.parse_iso(body.start)
    is_demo = True
    if body.company_id:
        c = db.one("SELECT is_demo FROM companies WHERE id = ?", (body.company_id,))
        is_demo = bool(c and c["is_demo"])
    problems = scheduling.violations(start, is_demo=is_demo, exclude_meeting=body.meeting_id)
    return {"valid": not problems, "violations": problems, "label": scheduling.fmt(start)}


class BookBody(BaseModel):
    company_id: int
    start: str


@app.post("/api/meetings")
def book_meeting(body: BookBody):
    return scheduling.book(body.company_id, body.start, tentative=False, actor="approval",
                           notes="Booked by the Growth Lead")


class RescheduleBody(BaseModel):
    start: str


@app.post("/api/meetings/{mid}/reschedule")
def reschedule(mid: int, body: RescheduleBody):
    return scheduling.reschedule(mid, body.start, actor="approval")


@app.post("/api/meetings/{mid}/ask-move")
def ask_move(mid: int, body: RescheduleBody):
    """Write the prospect a message asking to move the call. The call itself does not move."""
    return {"draft_id": scheduling.ask_to_move(mid, body.start)}


@app.post("/api/meetings/{mid}/cancel")
def cancel_meeting(mid: int, body: RejectBody):
    return scheduling.cancel(mid, body.reason, actor="approval")


# ---------------------------------------------------------------- activity

@app.get("/api/activity")
def activity(agent: str | None = None, kind: str | None = None, company_id: int | None = None,
             before: int | None = None, limit: int = Query(100, le=500)):
    sql = "SELECT e.*, c.name AS company FROM events e LEFT JOIN companies c ON c.id = e.company_id WHERE 1=1"
    params: list[Any] = []
    for col, val in (("e.agent", agent), ("e.kind", kind), ("e.company_id", company_id)):
        if val is not None:
            sql += f" AND {col} = ?"
            params.append(val)
    if before:
        sql += " AND e.id < ?"
        params.append(before)
    rows = db.q(sql + " ORDER BY e.id DESC LIMIT ?", (*params, limit))
    for r in rows:
        r["detail"] = db.loads(r.pop("detail_json"), None)
    return rows


# What a company still needs from the user, by status: the reason its latest run is not simply "done".
RUN_NEEDS = {"awaiting_approval": "Email waiting for your approval", "approved": "Approved, not sent yet",
             "needs_review": "Is it a fit? You decide", "contact_missing": "No contact found: add one",
             "replied": "Reply waiting for your answer", "meeting_pending": "Answer their proposed time",
             "follow_up_due": "Follow-up due", "rejected": "You rejected the draft"}


@app.get("/api/activity/runs")
def activity_runs(limit: int = Query(300, le=1000)):
    """One row per company run: the agent steps it took, how it ended, and whether it now waits for the user."""
    tasks_ = db.q("SELECT t.id, t.run_id, t.company_id, t.agent, t.status, t.error, t.summary, t.created_at, "
                  "t.finished_at, t.duration_ms, c.name AS company, c.is_demo, c.status AS company_status "
                  "FROM tasks t JOIN companies c ON c.id = t.company_id ORDER BY t.id DESC LIMIT 4000")
    runs_: dict[tuple, dict] = {}
    newest: set[int] = set()
    for t in tasks_:
        key = (t["company_id"], t["run_id"])
        r = runs_.get(key)
        if r is None:
            r = runs_[key] = {"company_id": t["company_id"], "company": t["company"], "is_demo": bool(t["is_demo"]),
                              "latest": t["company_id"] not in newest, "status": t["company_status"], "steps": [], "ms": 0}
            newest.add(t["company_id"])
        r["steps"].append({k: t[k] for k in ("id", "agent", "status", "error", "summary", "created_at", "finished_at")})
        r["ms"] += t["duration_ms"] or 0
    out = []
    for r in runs_.values():
        r["steps"].reverse()
        last = {s["agent"]: s for s in r["steps"]}.values()  # a retry replaces the earlier attempt
        failed = [s for s in last if s["status"] == "failed"]
        if any(s["status"] in ("queued", "running") for s in r["steps"]):
            group, why = "working", ""
        elif failed:
            group, why = "failed", failed[-1]["error"] or failed[-1]["summary"] or "The step failed"
        elif r["latest"] and r["status"] in RUN_NEEDS:
            group, why = "needs", RUN_NEEDS[r["status"]]
        else:
            group, why = "done", ""
        r.update(group=group, why=why, at=max(s["finished_at"] or s["created_at"] for s in r["steps"]))
        out.append(r)
    out.sort(key=lambda r: r["at"], reverse=True)
    return {"runs": out[:limit], "counts": {g: sum(1 for r in out if r["group"] == g) for g in ("needs", "working", "done", "failed")}}


@app.get("/api/agents")
def agents_summary():
    rows = db.q("SELECT agent, status, COUNT(*) n FROM tasks GROUP BY agent, status")
    out: dict[str, dict] = {}
    for r in rows:
        out.setdefault(r["agent"], {"agent": r["agent"], "label": orch.AGENT_LABELS.get(r["agent"], r["agent"])})[r["status"]] = r["n"]
    durations: dict[str, list[int]] = {}
    for r in db.q("SELECT agent, duration_ms FROM tasks WHERE duration_ms IS NOT NULL AND status = 'succeeded' "
                  "ORDER BY id DESC LIMIT 2000"):
        durations.setdefault(r["agent"], []).append(r["duration_ms"])
    for agent, row in out.items():
        ds = sorted(durations.get(agent, []))
        done = row.get("succeeded", 0) + row.get("failed", 0)
        row["success_rate"] = round(row.get("succeeded", 0) / done, 3) if done else None
        row["p50_ms"] = ds[len(ds) // 2] if ds else None
        row["p90_ms"] = ds[min(len(ds) - 1, int(len(ds) * 0.9))] if ds else None
        row["timed"] = len(ds)
    order = list(orch.AGENT_LABELS)
    return sorted(out.values(), key=lambda r: order.index(r["agent"]) if r["agent"] in order else 99)


# ---------------------------------------------------------------- learning

@app.get("/api/learning")
def learning_state():
    prefs = db.q("SELECT * FROM preferences WHERE status != 'removed' ORDER BY CASE status WHEN 'suggested' THEN 0 "
                 "WHEN 'active' THEN 1 WHEN 'candidate' THEN 2 ELSE 3 END, kind")
    matches = draft_checks.waiting_matches()
    for p in prefs:
        p["evidence"] = db.loads(p.pop("evidence_json"), None)
        p["label"] = learning.KIND_LABELS.get(p["kind"], p["kind"])
        p["waiting"] = len(matches.get(p["value"], [])) if p["kind"] == "avoid_phrase" else 0
    edited = db.q("SELECT d.id, d.subject, d.original_subject, d.body, d.original_body, d.approved_at, c.name AS company "
                  "FROM drafts d JOIN companies c ON c.id = d.company_id WHERE d.approved_at IS NOT NULL "
                  "AND d.kind = 'initial' ORDER BY d.approved_at DESC LIMIT 20")
    history = []
    for d in edited:
        d["edited"] = d["body"].strip() != d["original_body"].strip() or d["subject"] != d["original_subject"]
        d["observations"] = db.q("SELECT kind, value FROM edit_observations WHERE draft_id = ?", (d["id"],))
        d["words_before"] = learning.word_count(d["original_body"])
        d["words_after"] = learning.word_count(d["body"])
        history.append(d)
    approved = [h for h in history if h["edited"] is not None]
    return {"disagreement": learning.disagreement_over_time(), "wrong_calls": learning.wrong_calls(), "preferences": prefs, "history": history, "min_support": learning.MIN_SUPPORT,
            "stats": {"approved": len(approved), "edited": sum(1 for h in approved if h["edited"]),
                      "unchanged": sum(1 for h in approved if not h["edited"]),
                      "observations": db.scalar("SELECT COUNT(*) FROM edit_observations") or 0},
            "kinds": learning.KIND_LABELS}


class PrefBody(BaseModel):
    kind: str
    value: str


@app.post("/api/preferences")
def add_pref(body: PrefBody):
    return {"id": learning.add_manual(body.kind, body.value)}


class PrefUpdate(BaseModel):
    value: str | None = None
    status: Literal["active", "disabled", "candidate", "suggested"] | None = None


@app.put("/api/preferences/{pid}")
def update_pref(pid: int, body: PrefUpdate):
    learning.update_pref(pid, body.value, body.status)
    return {"ok": True}


@app.delete("/api/preferences/{pid}")
def delete_pref(pid: int):
    learning.remove_pref(pid)
    return {"ok": True}


class LearningPreview(BaseModel):
    draft_id: int
    pref_ids: list[int] = Field(default_factory=list)


@app.post("/api/learning/preview")
def learning_preview(body: LearningPreview):
    """What the chosen preferences would change in one draft (the agent's original text). Saves nothing."""
    d = db.one("SELECT * FROM drafts WHERE id = ?", (body.draft_id,))
    if not d:
        raise LookupError("Draft not found")
    if d["kind"] != "initial":
        raise ValueError("Preview works on first emails; replies are written for one conversation")
    chosen = set(body.pref_ids)
    prefs = [p for p in db.q("SELECT * FROM preferences WHERE status != 'removed' ORDER BY kind, id") if p["id"] in chosen]
    contact = db.one("SELECT name FROM contacts WHERE id = ?", (d["contact_id"],)) if d["contact_id"] else None
    company = db.one("SELECT name FROM companies WHERE id = ?", (d["company_id"],)) or {"name": ""}
    first = ((contact or {}).get("name") or "").split(" ")[0]
    struct = learning.struct_from_text(d["original_subject"], d["original_body"])
    struct, applied = learning.apply_preferences(struct, prefs)
    subject, text = struct.render(first, company["name"], db.get_setting("sender_name", "Alex from Sprinto"))
    return {"subject_before": d["original_subject"], "subject_after": subject, "before": d["original_body"], "after": text,
            "applied": applied, "words_before": learning.word_count(d["original_body"]), "words_after": learning.word_count(text)}


@app.post("/api/learning/reset")
def reset_learning():
    learning.reset()
    return {"ok": True}


# ---------------------------------------------------------------- settings & integrations

@app.get("/api/settings")
def get_settings():
    return {"rubric": qualification.get_rubric(), "contact_rubric": contact_rubric.get(), "contact_steps": contact_rubric.STEPS, "sender_name": db.get_setting("sender_name", "Alex from Sprinto"),
            "scheduling": scheduling.rules(), "follow_ups": followups.follow_up_settings(),
            "controls": controls.get(), "paused": controls.paused(), "competitors": finder.competitors(),
            "product_facts": personalization.product_facts(), "sign_in": auth.enabled(), "live_email": mailer.live(),
            "hunter_live": bool(config.settings.hunter_api_key), "public_url": booking.base_url(), "hosted": config.settings.serverless,
            "morning_ready": not config.settings.serverless or bool(config.settings.cron_secret),
            "signal_categories": __import__("app.agents.research", fromlist=["CATEGORIES"]).CATEGORIES}


class SettingsBody(BaseModel):
    rubric: dict | None = None
    contact_rubric: dict | None = None
    sender_name: str | None = None
    scheduling: dict | None = None
    follow_ups: dict | None = None
    controls: dict | None = None
    competitors: list[str] | None = None
    product_facts: list[str] | None = None


@app.put("/api/settings")
def put_settings(body: SettingsBody):
    if body.rubric is not None:
        db.set_setting("icp_rubric", qualification.validate_rubric(body.rubric))
        db.log_event("qualify", "decision", "ICP rubric updated by the Growth Lead")
    if body.contact_rubric is not None:
        db.set_setting("contact_rubric", contact_rubric.validate(body.contact_rubric))
        db.log_event("contacts", "decision", "Contact rubric updated by the Growth Lead")
    if body.sender_name is not None:
        if not body.sender_name.strip():
            raise ValueError("Sender name cannot be empty")
        db.set_setting("sender_name", body.sender_name.strip()[:80])
    if body.scheduling is not None:
        s = {**scheduling.rules(), **body.scheduling}
        if not (0 <= int(s["buffer_minutes"]) <= 120 and 0 <= int(s["min_lead_hours"]) <= 72 and 1 <= int(s["horizon_days"]) <= 60):
            raise ValueError("Scheduling settings out of range")
        db.set_setting("scheduling", {k: int(v) for k, v in s.items()})
    if body.follow_ups is not None:
        db.set_setting("follow_ups", followups.validate(body.follow_ups))
    if body.controls is not None:
        controls.save(body.controls)
    if body.competitors is not None:
        finder.save_competitors(body.competitors)
    if body.product_facts is not None:
        personalization.save_product_facts(body.product_facts)
    return get_settings()


class RubricPreview(BaseModel):
    rubric: dict


@app.post("/api/settings/rubric/preview")
def preview_rubric(body: RubricPreview):
    """What a draft rubric would decide for every researched company, from their stored evidence. Saves nothing.
    Uses the deterministic rules engine, so it is fast and free; companies scored by Groq may differ slightly."""
    import copy
    rubric = qualification.validate_rubric(copy.deepcopy(body.rubric))
    companies = db.q("SELECT * FROM companies WHERE business_model IS NOT NULL")
    evidence: dict[int, list[dict]] = {}
    for e in db.q("SELECT * FROM evidence WHERE company_id IN (SELECT id FROM companies WHERE business_model IS NOT NULL)"):
        evidence.setdefault(e["company_id"], []).append(e)
    counts = {"qualified": 0, "needs_review": 0, "disqualified": 0}
    changes = []
    spread = [[0, 0, 0] for _ in range(20)]  # companies per 5 points of score: pass, ask, turned down
    for c in companies:
        result = qualification.score(rubric, qualification.rule_verdicts(rubric, c, evidence.get(c["id"], [])))
        counts[result["decision"]] += 1
        spread[min(19, int(result["score"] // 5))][list(counts).index(result["decision"])] += 1
        if c["icp_decision"] and c["icp_decision"] != result["decision"]:
            changes.append({"id": c["id"], "name": c["name"], "from": c["icp_decision"], "to": result["decision"], "score": result["score"]})
    current = db.scalar("SELECT COUNT(*) FROM companies WHERE business_model IS NOT NULL AND icp_decision = 'qualified'") or 0
    changes.sort(key=lambda x: (x["to"] != "qualified", -x["score"]))
    return {"researched": len(companies), **counts, "current_qualified": current, "changes": len(changes), "examples": changes[:6], "spread": spread}


@app.post("/api/settings/contacts/preview")
def preview_contact_rubric(body: RubricPreview):
    """The people already found and the practice people, under a draft contact rubric. Saves nothing, looks nobody up."""
    rubric = contact_rubric.validate(body.rubric)
    test = rubric_evals.people(rubric)
    return {**contact_rubric.preview(rubric), "correct": test["correct"], "total": test["total"], "wrong": [r for r in test["rows"] if not r["ok"]]}


@app.post("/api/settings/rubric/reset")
def reset_rubric():
    db.set_setting("icp_rubric", qualification.DEFAULT_RUBRIC)
    db.set_setting("contact_rubric", contact_rubric.DEFAULT)
    return {"rubric": qualification.DEFAULT_RUBRIC, "contact_rubric": contact_rubric.DEFAULT}


# What stops working (or falls back) when each service is not connected, in the Growth Lead's words.
IMPACT = {
    "db": "Without a shared database each server instance keeps its own data, so visitors can see different pipelines.",
    "llm": "Agents fall back to their rules engine: research, scoring and drafts still work, but read more templated.",
    "web": "Research can't read company websites, so new companies stop at research.",
    "hunter": "No automatic decision-maker lookup for real domains: add each contact by hand.",
    "email": "Approved emails go to the simulated outbox instead of the prospect.",
    "calendar": "Meetings are held on the demo calendar, not your real one.",
    "crm": "Records stay in Sprinto's own database; HubSpot is not updated.",
    "news": "The funding-news finder has no headlines to read.",
}


@app.get("/api/integrations")
def integrations(request: Request):
    # with the company, so the page can say whether it is still stuck and link to it
    last_errors = db.q("SELECT e.agent, e.summary, e.ts, e.company_id, c.name AS company, c.status AS company_status "
                       "FROM events e LEFT JOIN companies c ON c.id = e.company_id WHERE e.kind = 'error' ORDER BY e.id DESC LIMIT 40")
    return {"problems": problems.listing(), "items": _integration_items(_origin(request)), "recent_errors": last_errors, "hosted": config.settings.serverless}


def _integration_items(origin: str | None = None) -> list[dict]:
    s = config.settings
    g = {**google.status(origin), "checked_at": gmail.checked_at()}
    works = not g["expired"] and not g["needs_password"]
    env = ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", *(["SPRINTO_PASSWORD"] if g["needs_password"] else [])]
    llm = get_llm()
    failures = {r["target"]: r for r in db.q(
        "SELECT s.target, s.detail, s.created_at AS at FROM crm_syncs s WHERE s.status = 'failed' AND s.id = "
        "(SELECT MAX(x.id) FROM crm_syncs x WHERE x.status = 'failed' AND x.target = s.target)")}
    shared = s.shared_db
    items = [
        {"key": "db", "name": "Database", "purpose": "Where every company, draft, reply and meeting is stored",
         "status": "connected" if shared else ("local_only" if not s.serverless else "disabled"),
         "mode": {"postgres": "Postgres (Neon), shared by every server instance",
                  "turso": "Turso, shared by every server instance"}.get(db.backend()) if shared else (
                 "Local SQLite file" if not s.serverless
                 else "Temporary file per server instance: data can differ between visits and resets"),
         "env": ["DATABASE_URL"],
         "note": "On Vercel, connect a Neon Postgres database (Storage tab) so all visitors see the same data and it is kept."},
        {"key": "llm", "name": "Groq", "purpose": "Research interpretation, qualification, drafting, reply triage",
         "status": "connected" if llm.available else "not_configured", "mode": llm.name if llm.available else "Rules engine",
         "env": ["GROQ_API_KEY", "SPRINTO_LLM_MODEL"],
         "note": "Without a key every agent uses its deterministic rules engine and labels its output 'rules'."},
        {"key": "web", "name": "Website research", "purpose": "Fetches public company pages",
         "status": "connected" if s.web_research_enabled else "disabled", "mode": "Live HTTPS fetch (demo domains use canned pages)",
         "env": ["SPRINTO_DISABLE_WEB"], "note": "Demo companies on .example domains are always served from demo pages."},
        {"key": "hunter", "name": "Hunter.io", "purpose": "Decision-maker emails and verification",
         "status": "connected" if s.hunter_api_key else "not_configured",
         "mode": "Live" if s.hunter_api_key else "Demo directory only (live domains need a manual contact)",
         "env": ["HUNTER_API_KEY"], "note": "Only Hunter's verification marks an email as verified."},
        {"key": "email", "name": "Email delivery", "purpose": "Sends approved emails and reads the replies",
         "status": "connected" if (g["sending"] and works) or (s.smtp_enabled and not g["sending"]) else "simulated",
         "mode": "Gmail" if g["sending"] else "Live SMTP" if s.smtp_enabled else "Simulated outbox: nothing leaves this machine",
         "env": env, "smtp": s.smtp_enabled and not g["sending"], "google": g,
         "note": "Gmail sends once you signed in with Google and switched sending on. " + (f"Every email goes to {config.FIXED_RECIPIENT}." if config.FIXED_RECIPIENT else "Demo recipients are always simulated.")},
        {"key": "calendar", "name": "Google Calendar", "purpose": "Availability and meeting booking",
         "status": "connected" if g["calendar"] and works else "simulated",
         "mode": "Google Calendar" if g["calendar"] else "Demo calendar (simulated bookings)",
         "env": env, "google": g, "invites": mailer.live(),
         "note": "Demo companies always book on the demo calendar."},
        {"key": "crm", "name": "HubSpot CRM", "purpose": "Prospect record sync",
         "status": "connected" if crm_adapter.get_external_crm() else "local_only",
         "mode": "HubSpot + local" if crm_adapter.get_external_crm() else "Local database only",
         "env": ["HUBSPOT_ACCESS_TOKEN"], "failure": failures.get("hubspot"),
         "note": "The local record is always kept; HubSpot is reported only when its API confirms the update."},
        {"key": "news", "name": "News discovery (RSS)", "purpose": "Google News and TechCrunch funding headlines",
         "status": "connected", "mode": "Public RSS — no key needed", "env": [],
         "note": "Headlines become candidates; you confirm each company's domain before research."},
    ]
    for it in items:
        it["impact"] = IMPACT.get(it["key"], "")
    return items


# ---------------------------------------------------------------- pages outside the app

def _page(html: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(html, status_code=status, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Security-Policy":
                        "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"})


@app.get("/login")
def login_page(request: Request):
    if auth.allowed("/", request.cookies.get(auth.COOKIE)):
        return RedirectResponse("/", status_code=303)
    return _page(pages.login())


@app.get("/how")
def how_page():
    return _page(pages.how())


@app.post("/login")
def login_submit(request: Request, password: str = Form("")):
    if not auth.enabled():
        return RedirectResponse("/", status_code=303)
    who = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()
    good = auth.check_password(password, who)
    if good is None:
        return _page(pages.login("Too many wrong tries. Wait five minutes, then try again."), 429)
    if not good:
        return _page(pages.login("That password is not right."), 401)
    out = RedirectResponse("/", status_code=303)
    out.set_cookie(auth.COOKIE, auth.issue(), max_age=auth.DAYS * 86400, httponly=True, samesite="lax",
                   secure=config.settings.serverless or request.url.scheme == "https")
    return out


@app.post("/api/sign-out")
def sign_out():
    out = JSONResponse({"ok": True})
    out.delete_cookie(auth.COOKIE)
    return out


@app.api_route("/book/{token}", methods=["GET", "HEAD"])
def book_page(token: str, t: str | None = None, move: int = 0):
    """Shows times. Opening this address never books anything, whoever or whatever opens it."""
    try:
        ctx = booking.load(token)
        if ctx["meeting"]:
            return _page(pages.choose(token, ctx, moving=True) if move else pages.booked(token, ctx))
        if t:
            start = booking.parse_slot(t)
            if not scheduling.violations(start, is_demo=bool(ctx["company"]["is_demo"])):
                return _page(pages.confirm(token, ctx, start))
            return _page(pages.choose(token, ctx, problem="That time is no longer free.", near=booking.nearest(ctx["company"], start)))
        return _page(pages.choose(token, ctx))
    except booking.BookingError as exc:
        return _page(pages.message(exc.title, exc.detail), exc.status)
    except SchedulingError as exc:
        return _page(pages.message("Times can't be shown right now", str(exc)), 503)


def _book_action(token: str, t: str, moving: bool):
    try:
        meeting = booking.move(token, t) if moving else booking.book(token, t)
        ctx = {**booking.load(token), "meeting": meeting}
        return _page(pages.booked(token, ctx, "Your call has moved." if moving else ""))
    except booking.BookingError as exc:
        return _page(pages.message(exc.title, exc.detail), exc.status)
    except SchedulingError as exc:
        ctx = booking.load(token)
        if not exc.violations:
            return _page(pages.message("The time could not be booked", str(exc)), 503)
        near = booking.nearest(ctx["company"], booking.parse_slot(t), exclude_meeting=ctx["meeting"]["id"] if moving and ctx["meeting"] else None)
        return _page(pages.choose(token, ctx, moving=moving, problem="That time is no longer free.", near=near), 409)


@app.post("/book/{token}")
def book_submit(token: str, t: str = Form("")):
    return _book_action(token, t, False)


@app.post("/book/{token}/move")
def book_move(token: str, t: str = Form("")):
    return _book_action(token, t, True)


# ---------------------------------------------------------------- Google: one sign-in for Gmail and Calendar

STATE_COOKIE = "sprinto_google"


def _origin(request: Request) -> str:
    """The address this copy is open at. Google only returns to addresses registered with it, so a made-up one leads nowhere."""
    scheme = "https" if config.settings.serverless else request.url.scheme
    return f"{scheme}://{request.headers.get('host', '').lower()}"


def _back(result: str) -> RedirectResponse:
    out = RedirectResponse(f"/#/integrations?google={result}", status_code=303)
    out.delete_cookie(STATE_COOKIE, path="/api/google")
    return out


@app.get("/api/google/connect")
def google_connect(request: Request):
    """Send the Growth Lead to Google's own sign-in page. The random state ties the answer to this browser."""
    if not google.ready():
        return _back("setup")
    if google.needs_password():
        return _back("password")
    state, origin = google.new_state(), _origin(request)
    out = RedirectResponse(google.sign_in_url(origin, state), status_code=303)
    out.set_cookie(STATE_COOKIE, state, max_age=900, httponly=True, samesite="lax", path="/api/google", secure=origin.startswith("https"))
    return out


@app.get("/api/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    import hmac as _hmac
    mine = request.cookies.get(STATE_COOKIE) or ""
    if not mine or not _hmac.compare_digest(mine.encode(), state.encode()):
        return _back("state")
    if error or not code:
        return _back("denied")
    if not google.ready() or google.needs_password():
        return _back("password" if google.ready() else "setup")
    try:
        allowed = google.finish_sign_in(code, _origin(request))
    except google.GoogleError as exc:
        db.log_event("orchestrator", "error", f"Connecting Google failed: {problems.redact(str(exc))}")
        return _back(exc.reason)
    return _back("ok" if len(allowed) == 2 else "only_" + allowed[0])


class OnBody(BaseModel):
    on: bool


@app.post("/api/gmail/sending")
def gmail_sending(body: OnBody):
    try:
        gmail.set_sending(body.on)
    except google.GoogleError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=409)
    return google.status()


@app.post("/api/google/disconnect")
def google_disconnect():
    return {"cancelled_at_google": google.disconnect()}


@app.post("/api/mailbox/check")
def check_mail(force: bool = False):
    """Look for new replies now. The app calls this while it is open, every 15 seconds with Gmail and once a minute otherwise, for everybody together."""
    if not mailbox.configured() or controls.paused():
        return {"new": 0, "looked": False}
    now = time.time()
    if not force and now - float(db.get_setting("mail_checked", 0) or 0) < mailbox.every() - 3:
        return {"new": 0, "looked": False}
    db.set_setting("mail_checked", now)
    try:
        return {"new": mailbox.check(force=force), "looked": True}
    except mailbox.MailboxError as exc:
        return JSONResponse({"detail": f"{exc}. The Integrations page says what to do"}, status_code=502) if force else {"new": 0, "looked": False}


@app.get("/api/cron/morning")
def cron_morning(request: Request):
    """Called by the host's scheduler on weekday mornings. It needs the scheduler's own secret and does only what is switched on."""
    import hmac as _hmac
    secret = config.settings.cron_secret
    if not secret or not _hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {secret}"):
        return JSONResponse({"detail": "Not allowed"}, status_code=401)
    out: dict[str, Any] = {"paused": bool(controls.paused())}
    if not controls.paused():
        out["follow_ups"] = followups.work()
        if mailbox.configured():
            try:
                out["replies"] = mailbox.check()
            except mailbox.MailboxError:
                out["replies"] = None
        out["search"] = controls.run_morning()
        orch.stay_awake(45, _more())  # the host pauses this instance once the answer is sent
    return out


# ---------------------------------------------------------------- frontend

app.mount("/static", StaticFiles(directory=STATIC), name="static")


_asset_cache: tuple[float, str] = (-1.0, "")


def asset_version() -> str:
    """A hash of the frontend files: changes exactly when their content changes, so it busts caches after an edit
    or a redeploy (deploy platforms can reset file times, which made a time-based version unreliable)."""
    global _asset_cache
    files = sorted(f for f in STATIC.iterdir() if f.is_file())
    stamp = max(f.stat().st_mtime for f in files)
    if stamp != _asset_cache[0]:
        h = hashlib.sha1()
        for f in files:
            h.update(f.name.encode())
            h.update(f.read_bytes())
        _asset_cache = (stamp, h.hexdigest()[:12])
    return _asset_cache[1]


def _busy() -> bool:
    if controls.paused():
        return False
    return bool(db.scalar("SELECT COUNT(*) FROM tasks WHERE status IN ('queued','running') AND waiting_on IS NULL")
                or db.scalar("SELECT COUNT(*) FROM runs WHERE source = 'finder' AND status = 'running'"))


def _more():
    """Is there work left? Every two seconds it also takes over a company search that no instance is running."""
    looked = [0.0]

    def more() -> bool:
        if time.monotonic() - looked[0] > 2 and not controls.paused():
            looked[0] = time.monotonic()
            finder.take_over()
        return _busy()
    return more


@app.post("/api/worker/keepalive")
def keepalive(seconds: float = Query(25, ge=0, le=50)):
    """Serverless hosts (Vercel) pause an instance between requests, which would also pause the agent threads.
    While agents have work, the page keeps one of these requests open so the work runs to completion.
    Returns as soon as the queue is empty; costs almost nothing while it waits."""
    orch.requeue_abandoned()
    orch.stay_awake(seconds, _more())
    return {"busy": _busy(), "searching": bool(orch.searches)}


@app.get("/")
def index():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    v = asset_version()
    html = re.sub(r'(/static/[\w.-]+\.(?:css|js))"', rf'\1?v={v}"', html)  # every local asset gets the version stamp
    html = html.replace("<html lang=\"en\"", f"<html data-asset-version=\"{v}\" lang=\"en\"", 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})
