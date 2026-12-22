"""HTTP API and static frontend for the Sprinto AI Growth Agent."""
from __future__ import annotations

import hashlib
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import config, db, demo_data
from app import orchestrator as orch
from app.agents import approval, contacts, discovery, finder, followups, learning, qualification, replies, scheduling
from app.agents.approval import ApprovalError
from app.agents.scheduling import SchedulingError
from app.integrations import calendar as cal
from app.integrations import crm as crm_adapter
from app.llm import get_llm

STATIC = Path(__file__).resolve().parent.parent / "static"
_worker: orch.Worker | None = None


def startup() -> None:
    global _worker
    db.init()
    scheduling.seed_demo_calendar()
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
    response = await call_next(request)
    path = request.url.path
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
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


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


@app.exception_handler(ValueError)
async def _bad_value(_, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=422)


# ---------------------------------------------------------------- helpers

# List endpoints build their rows in a few batched queries rather than one query per row: with a shared hosted
# database every query is a network round trip, so 140 companies must not mean 140 extra queries.

def _in(ids) -> tuple[str, list]:
    ids = list(dict.fromkeys(i for i in ids if i is not None))
    return (",".join("?" for _ in ids) or "NULL"), ids


def _company_rows(rows: list[dict]) -> list[dict]:
    marks, ids = _in(c["id"] for c in rows)
    contacts = {r["company_id"]: {k: r[k] for k in ("id", "name", "title", "email", "email_status")} for r in db.q(
        f"SELECT company_id, id, name, title, email, email_status FROM contacts WHERE is_primary = 1 AND company_id IN ({marks})", ids)}
    return [{**c, "status_label": orch.STATUS_LABELS.get(c["status"], c["status"]), "contact": contacts.get(c["id"])} for c in rows]


def _company_row(c: dict) -> dict:
    return _company_rows([c])[0]


def _draft_rows(rows: list[dict]) -> list[dict]:
    cm, cids = _in(d["company_id"] for d in rows)
    companies = {c["id"]: c for c in db.q(f"SELECT id, name, domain, status, icp_score, is_demo FROM companies WHERE id IN ({cm})", cids)}
    km, kids = _in(d["contact_id"] for d in rows)
    contacts = {c["id"]: c for c in db.q(f"SELECT * FROM contacts WHERE id IN ({km})", kids)}
    ev_ids = {d["id"]: (db.loads(d["evidence_ids_json"], []) or []) for d in rows}
    em, eids = _in(i for ids in ev_ids.values() for i in ids)
    evidence = {e["id"]: e for e in db.q(f"SELECT * FROM evidence WHERE id IN ({em})", eids)}
    return [{**d, "company": companies.get(d["company_id"]), "contact": contacts.get(d["contact_id"]),
             "evidence": [evidence[i] for i in ev_ids[d["id"]] if i in evidence],
             "preferences_applied": db.loads(d["preferences_applied_json"], []),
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
    return {**r, "summary": db.loads(r["summary_json"], {}), "tasks": counts, "total": total, "done": done,
            "progress": round(done / total, 2) if total else 1.0, "companies": companies}


# ---------------------------------------------------------------- overview

@app.get("/api/overview")
def overview():
    count = lambda sql, p=(): db.scalar(sql, p) or 0  # noqa: E731
    researched = count("SELECT COUNT(*) FROM companies WHERE business_model IS NOT NULL")
    succeeded = count("SELECT COUNT(*) FROM tasks WHERE status = 'succeeded'")
    failed = count("SELECT COUNT(*) FROM tasks WHERE status = 'failed'")
    minutes = sum(orch.MINUTES_SAVED.get(r["agent"], 0) * r["n"] for r in
                  db.q("SELECT agent, COUNT(*) n FROM tasks WHERE status = 'succeeded' GROUP BY agent"))
    metrics = {
        "discovered": count("SELECT COUNT(*) FROM companies"),
        "researched": researched,
        "qualified": count("SELECT COUNT(*) FROM companies WHERE icp_decision = 'qualified'"),
        "contacts": count("SELECT COUNT(DISTINCT company_id) FROM contacts"),
        "awaiting_approval": count("SELECT COUNT(*) FROM drafts WHERE status = 'draft'"),
        "pending_replies": count("SELECT COUNT(*) FROM drafts WHERE status IN ('draft','approved') AND kind = 'reply'"),
        "sent": count("SELECT COUNT(*) FROM messages WHERE direction = 'out'"),
        "replies": count("SELECT COUNT(*) FROM messages WHERE direction = 'in'"),
        "interested": count("SELECT COUNT(DISTINCT company_id) FROM messages WHERE direction = 'in' AND classification IN "
                            "('interested','meeting_requested','meeting_proposed','reschedule_requested')"),
        "meetings": count("SELECT COUNT(*) FROM meetings WHERE status = 'confirmed'"),
        # outreach counted per company, so the step-to-step rates compare like with like
        "reached": count("SELECT COUNT(DISTINCT company_id) FROM messages WHERE direction = 'out'"),
        "replied_companies": count("SELECT COUNT(DISTINCT company_id) FROM messages WHERE direction = 'in'"),
        "meeting_companies": count("SELECT COUNT(DISTINCT company_id) FROM meetings WHERE status = 'confirmed'"),
        "minutes_saved": minutes,
        "success_rate": round(succeeded / (succeeded + failed), 3) if succeeded + failed else None,
        "failed_tasks": failed,
        "active_tasks": count("SELECT COUNT(*) FROM tasks WHERE status IN ('queued','running')"),
    }
    funnel = [{"key": k, "label": l, "value": metrics[k]} for k, l in (
        ("discovered", "Discovered"), ("researched", "Researched"), ("qualified", "Qualified"), ("contacts", "Contact found"),
        # every stage counts companies (not messages), so it matches the outreach strip beside it
        ("reached", "Emailed"), ("replied_companies", "Replied"), ("meeting_companies", "Meeting booked"))]
    # Replies first (a prospect is waiting), then follow-ups, then first emails.
    pending = _draft_rows(db.q(
        "SELECT * FROM drafts WHERE status = 'draft' ORDER BY CASE kind WHEN 'reply' THEN 0 WHEN 'follow_up' THEN 1 "
        "ELSE 2 END, created_at LIMIT 6"))
    drafted = {d["company_id"] for d in db.q("SELECT company_id FROM drafts WHERE status = 'draft'")}
    attention = _company_rows([c for c in db.q(
        "SELECT * FROM companies WHERE status IN ('failed','needs_review','contact_missing','follow_up_due','replied') "
        "ORDER BY updated_at DESC LIMIT 12") if c["id"] not in drafted][:8])
    activity = db.q("SELECT e.*, c.name AS company FROM events e LEFT JOIN companies c ON c.id = e.company_id "
                    "WHERE e.kind IN ('decision','approval','gate','learning','error','run') ORDER BY e.id DESC LIMIT 12")
    sources = [{"source": r["source"], "n": r["n"]} for r in db.q(
        "SELECT source, COUNT(*) n FROM companies GROUP BY source ORDER BY n DESC")]
    pick = lambda sql: [dict(r) for r in db.q(sql)]  # noqa: E731
    groups = {
        "waiting": pick("SELECT c.id, c.name FROM companies c JOIN drafts d ON d.company_id = c.id "
                        "WHERE d.status = 'draft' GROUP BY c.id, c.name, c.updated_at ORDER BY c.updated_at DESC"),
        "qualified": pick("SELECT id, name FROM companies WHERE icp_decision = 'qualified' ORDER BY icp_score DESC"),
        "meetings": pick("SELECT c.id, c.name FROM companies c JOIN meetings m ON m.company_id = c.id "
                         "WHERE m.status = 'confirmed' GROUP BY c.id, c.name ORDER BY MIN(m.start_utc)"),
    }
    return {"metrics": metrics, "funnel": funnel, "attention": attention, "pending_drafts": pending, "activity": activity,
            "sources": sources, "groups": groups,
            "agent_labels": orch.AGENT_LABELS}


@app.get("/api/meta")
def meta():
    return {"llm": {"available": get_llm().available, "model": get_llm().name},
            "demo_companies": db.scalar("SELECT COUNT(*) FROM companies WHERE is_demo = 1") or 0,
            "awaiting_approval": db.scalar("SELECT COUNT(*) FROM drafts WHERE status = 'draft'") or 0,
            "needs_attention": db.scalar("SELECT COUNT(*) FROM messages WHERE direction='in' AND needs_human = 1 "
                                         "AND company_id IN (SELECT id FROM companies WHERE status = 'replied')") or 0,
            "active_tasks": db.scalar("SELECT COUNT(*) FROM tasks WHERE status IN ('queued','running')") or 0,
            "status_labels": orch.STATUS_LABELS, "agent_labels": orch.AGENT_LABELS,
            "sender_name": db.get_setting("sender_name", "Alex from Sprinto"), "asset_version": asset_version(),
            "companies": db.scalar("SELECT COUNT(*) FROM companies") or 0,
            "icp_threshold": qualification.get_rubric().get("threshold", 65),
            "hunter_live": bool(config.settings.hunter_api_key),
            "serverless": config.settings.serverless,
            "finder_running": bool(db.scalar("SELECT COUNT(*) FROM runs WHERE source = 'finder' AND status = 'running'")),
            "pending_replies": db.scalar("SELECT COUNT(*) FROM drafts WHERE status = 'draft' AND kind = 'reply'") or 0,
            "needs_fixing": db.scalar("SELECT COUNT(*) FROM companies WHERE status IN "
                                      "('failed','needs_review','contact_missing','cancelled')") or 0}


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
    limit: int = 10


@app.get("/api/discovery/find/plan")
def find_plan():
    """What a search would do right now: the rubric it follows, the searches it would run, and which sources are usable."""
    rubric = qualification.get_rubric()
    return {"threshold": rubric["threshold"], "stages": finder.target_stages(rubric), "queries": finder.build_queries(rubric),
            "criteria": [{"label": c["label"], "weight": c["weight"], "required": bool(c.get("required"))}
                         for c in rubric["criteria"] if c.get("weight", 0) > 0],
            "sources": finder.SOURCES}


@app.post("/api/discovery/find")
def find_start(body: FindBody):
    if db.scalar("SELECT COUNT(*) FROM runs WHERE source = 'finder' AND status = 'running'"):
        raise HTTPException(409, "A company search is already running. Wait for it to finish or cancel it from the run list.")
    return {"run_id": finder.start(body.limit)}


@app.get("/api/discovery/find/latest")
def find_latest():
    row = db.one("SELECT id FROM runs WHERE source = 'finder' ORDER BY id DESC LIMIT 1")
    return finder.results(row["id"]) if row else None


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


@app.post("/api/discovery/candidates/{cid}/dismiss")
def dismiss_candidate(cid: int):
    db.update("discovery_candidates", cid, {"status": "dismissed"})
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


@app.post("/api/tasks/{task_id}/retry")
def retry_task(task_id: int):
    return {"task_id": orch.retry_task(task_id)}


# ---------------------------------------------------------------- companies

SORTS = {"recent": "COALESCE(last_activity_at, updated_at) DESC", "score": "icp_score IS NULL, icp_score DESC",
         "name": "LOWER(name)", "status": "status"}


@app.get("/api/companies")
def companies(q: str | None = None, status: str | None = None, decision: str | None = None,
              sort: str = "recent", demo: bool | None = None):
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
    return _company_rows(db.q(sql, params))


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
        "company": _company_row(c), "qualification": qual, "evidence": evidence,
        "contacts": db.q("SELECT * FROM contacts WHERE company_id = ? ORDER BY is_primary DESC, rank_score DESC", (cid,)),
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
    out = _draft_row(d)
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


@app.post("/api/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, body: ApproveBody):
    d = approval.approve(draft_id, body.subject, body.body)
    result: dict[str, Any] = {"draft": _draft_row(d)}
    if body.send:
        sent = approval.send(draft_id)
        result.update({"draft": _draft_row(sent["draft"]), "delivery": sent["delivery"]})
    return result


class RejectBody(BaseModel):
    reason: str = ""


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


@app.post("/api/drafts/{draft_id}/send")
def send_draft(draft_id: int):
    out = approval.send(draft_id)
    return {"draft": _draft_row(out["draft"]), "delivery": out["delivery"]}


# ---------------------------------------------------------------- inbox

@app.get("/api/inbox")
def inbox(filter: str = "all"):
    rows = db.q("SELECT c.*, (SELECT MAX(id) FROM messages m WHERE m.company_id = c.id) AS last_msg "
                "FROM companies c WHERE EXISTS (SELECT 1 FROM messages m WHERE m.company_id = c.id) ORDER BY last_msg DESC")
    out = []
    for c in rows:
        msgs = db.q("SELECT * FROM messages WHERE company_id = ? ORDER BY id", (c["id"],))
        last_in = next((m for m in reversed(msgs) if m["direction"] == "in"), None)
        pending = db.q("SELECT id, kind, subject FROM drafts WHERE company_id = ? AND status IN ('draft','approved') "
                       "AND kind != 'initial'", (c["id"],))
        item = {"company": _company_row(c), "messages": msgs, "last_inbound": last_in, "pending_drafts": pending}
        if filter == "needs_action" and not (pending or (last_in and last_in["needs_human"] and c["status"] == "replied")
                                             or c["status"] == "follow_up_due"):
            continue
        if filter == "replied" and not last_in:
            continue
        if filter == "awaiting" and last_in:
            continue
        out.append(item)
    return out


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


@app.get("/api/calendar/busy")
def busy(days: int = 7):
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    blocks = cal.get_calendar(for_demo_company=True).busy(now, now + timedelta(days=days))
    return [{"start": s.isoformat(), "end": e.isoformat(), "title": t, "label": scheduling.fmt(s)} for s, e, t in blocks]


class SlotBody(BaseModel):
    start: str
    company_id: int | None = None


@app.post("/api/meetings/validate")
def validate_slot(body: SlotBody):
    start = scheduling.parse_iso(body.start)
    is_demo = True
    if body.company_id:
        c = db.one("SELECT is_demo FROM companies WHERE id = ?", (body.company_id,))
        is_demo = bool(c and c["is_demo"])
    problems = scheduling.violations(start, is_demo=is_demo)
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
    prefs = db.q("SELECT * FROM preferences WHERE status != 'removed' ORDER BY CASE status WHEN 'active' THEN 0 "
                 "WHEN 'candidate' THEN 1 ELSE 2 END, kind")
    for p in prefs:
        p["evidence"] = db.loads(p.pop("evidence_json"), None)
        p["label"] = learning.KIND_LABELS.get(p["kind"], p["kind"])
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
    return {"preferences": prefs, "history": history, "min_support": learning.MIN_SUPPORT,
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
    status: Literal["active", "disabled"] | None = None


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
    return {"rubric": qualification.get_rubric(), "sender_name": db.get_setting("sender_name", "Alex from Sprinto"),
            "scheduling": scheduling.rules(), "follow_ups": followups.follow_up_settings(),
            "signal_categories": __import__("app.agents.research", fromlist=["CATEGORIES"]).CATEGORIES}


class SettingsBody(BaseModel):
    rubric: dict | None = None
    sender_name: str | None = None
    scheduling: dict | None = None
    follow_ups: dict | None = None


@app.put("/api/settings")
def put_settings(body: SettingsBody):
    if body.rubric is not None:
        db.set_setting("icp_rubric", qualification.validate_rubric(body.rubric))
        db.log_event("qualify", "decision", "ICP rubric updated by the Growth Lead")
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
        f = {**followups.follow_up_settings(), **body.follow_ups}
        if not (1 <= int(f["business_days"]) <= 30 and 0 <= int(f["max_follow_ups"]) <= 5):
            raise ValueError("Follow-up settings out of range")
        db.set_setting("follow_ups", {k: int(v) for k, v in f.items()})
    return get_settings()


class RubricPreview(BaseModel):
    rubric: dict


@app.post("/api/settings/rubric/preview")
def preview_rubric(body: RubricPreview):
    """What a draft rubric would decide for every researched company, from their stored evidence. Saves nothing.
    Uses the deterministic rules engine, so it is fast and free; companies scored by Claude may differ slightly."""
    import copy
    rubric = qualification.validate_rubric(copy.deepcopy(body.rubric))
    companies = db.q("SELECT * FROM companies WHERE business_model IS NOT NULL")
    evidence: dict[int, list[dict]] = {}
    for e in db.q("SELECT * FROM evidence WHERE company_id IN (SELECT id FROM companies WHERE business_model IS NOT NULL)"):
        evidence.setdefault(e["company_id"], []).append(e)
    counts = {"qualified": 0, "needs_review": 0, "disqualified": 0}
    changes = []
    for c in companies:
        result = qualification.score(rubric, qualification.rule_verdicts(rubric, c, evidence.get(c["id"], [])))
        counts[result["decision"]] += 1
        if c["icp_decision"] and c["icp_decision"] != result["decision"]:
            changes.append({"id": c["id"], "name": c["name"], "from": c["icp_decision"], "to": result["decision"], "score": result["score"]})
    current = db.scalar("SELECT COUNT(*) FROM companies WHERE business_model IS NOT NULL AND icp_decision = 'qualified'") or 0
    changes.sort(key=lambda x: (x["to"] != "qualified", -x["score"]))
    return {"researched": len(companies), **counts, "current_qualified": current, "changes": len(changes), "examples": changes[:6]}


@app.post("/api/settings/rubric/reset")
def reset_rubric():
    db.set_setting("icp_rubric", qualification.DEFAULT_RUBRIC)
    return qualification.DEFAULT_RUBRIC


@app.get("/api/integrations")
def integrations():
    s = config.settings
    llm = get_llm()
    failures = {r["target"]: r for r in db.q(
        "SELECT s.target, s.detail, s.created_at AS at FROM crm_syncs s WHERE s.status = 'failed' AND s.id = "
        "(SELECT MAX(x.id) FROM crm_syncs x WHERE x.status = 'failed' AND x.target = s.target)")}
    last_errors = db.q("SELECT agent, summary, ts FROM events WHERE kind = 'error' ORDER BY id DESC LIMIT 5")
    shared = s.shared_db
    return {"items": [
        {"key": "db", "name": "Database", "purpose": "Where every company, draft, reply and meeting is stored",
         "status": "connected" if shared else ("local_only" if not s.serverless else "disabled"),
         "mode": {"postgres": "Postgres (Neon), shared by every server instance",
                  "turso": "Turso, shared by every server instance"}.get(db.backend()) if shared else (
                 "Local SQLite file" if not s.serverless
                 else "Temporary file per server instance: data can differ between visits and resets"),
         "env": ["DATABASE_URL"],
         "note": "On Vercel, connect a Neon Postgres database (Storage tab) so all visitors see the same data and it is kept."},
        {"key": "llm", "name": "Claude (Anthropic)", "purpose": "Research interpretation, qualification, drafting, reply triage",
         "status": "connected" if llm.available else "not_configured", "mode": llm.name if llm.available else "Rules engine",
         "env": ["ANTHROPIC_API_KEY", "SPRINTO_LLM_MODEL"],
         "note": "Without a key every agent uses its deterministic rules engine and labels its output 'rules'."},
        {"key": "web", "name": "Website research", "purpose": "Fetches public company pages",
         "status": "connected" if s.web_research_enabled else "disabled", "mode": "Live HTTPS fetch (demo domains use canned pages)",
         "env": ["SPRINTO_DISABLE_WEB"], "note": "Demo companies on .example domains are always served from demo pages."},
        {"key": "hunter", "name": "Hunter.io", "purpose": "Decision-maker emails and verification",
         "status": "connected" if s.hunter_api_key else "not_configured",
         "mode": "Live" if s.hunter_api_key else "Demo directory only (live domains need a manual contact)",
         "env": ["HUNTER_API_KEY"], "note": "Only Hunter's verification marks an email as verified."},
        {"key": "email", "name": "Email delivery (SMTP)", "purpose": "Sends approved emails",
         "status": "connected" if s.smtp_enabled else "simulated",
         "mode": "Live SMTP" if s.smtp_enabled else "Simulated outbox — nothing leaves this machine",
         "env": ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "OUTREACH_LIVE_SEND=true"],
         "note": "Live sending needs SMTP credentials and OUTREACH_LIVE_SEND=true. Demo recipients are always simulated."},
        {"key": "calendar", "name": "Google Calendar", "purpose": "Availability and meeting booking",
         "status": "connected" if s.google_calendar_enabled else "simulated",
         "mode": "Google Calendar" if s.google_calendar_enabled else "Demo calendar (simulated bookings)",
         "env": ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "GOOGLE_CALENDAR_ID"],
         "note": "Demo companies always book on the demo calendar."},
        {"key": "crm", "name": "HubSpot CRM", "purpose": "Prospect record sync",
         "status": "connected" if crm_adapter.get_external_crm() else "local_only",
         "mode": "HubSpot + local" if crm_adapter.get_external_crm() else "Local database only",
         "env": ["HUBSPOT_ACCESS_TOKEN"], "failure": failures.get("hubspot"),
         "note": "The local record is always kept; HubSpot is reported only when its API confirms the update."},
        {"key": "news", "name": "News discovery (RSS)", "purpose": "Google News and TechCrunch funding headlines",
         "status": "connected", "mode": "Public RSS — no key needed", "env": [],
         "note": "Headlines become candidates; you confirm each company's domain before research."},
    ], "recent_errors": last_errors}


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
    return bool(db.scalar("SELECT COUNT(*) FROM tasks WHERE status IN ('queued','running')")
                or db.scalar("SELECT COUNT(*) FROM runs WHERE source = 'finder' AND status = 'running'"))


@app.post("/api/worker/keepalive")
def keepalive(seconds: float = Query(25, ge=0, le=50)):
    """Serverless hosts (Vercel) pause an instance between requests, which would also pause the agent threads.
    While agents have work, the page keeps one of these requests open so the work runs to completion.
    Returns as soon as the queue is empty; costs almost nothing while it waits."""
    end = time.monotonic() + seconds
    while _busy() and time.monotonic() < end:
        time.sleep(0.5)
    return {"busy": _busy()}


@app.get("/")
def index():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    v = asset_version()
    for name in ("styles.css", "hud.css", "layout.css", "theme.css", "nav.css", "app.js"):  # every local asset gets the version stamp
        html = html.replace(f"/static/{name}\"", f"/static/{name}?v={v}\"")
    html = html.replace("<html lang=\"en\"", f"<html data-asset-version=\"{v}\" lang=\"en\"", 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})
