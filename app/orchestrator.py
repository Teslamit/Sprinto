"""Agent orchestration: a persistent task queue with a deterministic state machine.

* Every unit of agent work is a row in `tasks`; workers claim rows atomically.
* Agents return structured results that name the next agent(s) to enqueue.
* Failures retry with backoff, then park the company in `failed` with the
  failing stage recorded so it can be retried from the UI.
* Tasks left `running` by a crash/restart are re-queued on startup (resume).
* Cancellation is cooperative: queued tasks are cancelled immediately and
  running ones stop at their next checkpoint.
* Company status changes go through `transition()`, which enforces the rules
  that matter (nothing reaches `sent` without `approved`; `opted_out` is final).
"""
from __future__ import annotations

import threading
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from app import config, db, llm, problems

# ---------------------------------------------------------------- state machine

PRE_OUTREACH = {"new", "researching", "qualifying", "qualified", "needs_review", "disqualified", "finding_contact",
                "contact_missing", "drafting", "awaiting_approval", "rejected", "approved", "failed", "cancelled"}
POST_OUTREACH = {"sent", "replied", "meeting_pending", "meeting_booked", "nurture", "closed_lost", "follow_up_due"}
TERMINAL = {"opted_out"}
ALL_STATUSES = PRE_OUTREACH | POST_OUTREACH | TERMINAL

STATUS_LABELS = {
    "new": "Queued", "researching": "Researching", "qualifying": "Qualifying", "qualified": "Qualified, no email yet",
    "needs_review": "Needs review",
    "disqualified": "Not a fit", "finding_contact": "Finding contact", "contact_missing": "No contact found",
    "drafting": "Drafting", "awaiting_approval": "Awaiting approval", "rejected": "Draft rejected",
    "approved": "Approved", "failed": "Failed", "cancelled": "Cancelled", "sent": "Contacted",
    "replied": "Replied", "meeting_pending": "Scheduling", "meeting_booked": "Meeting booked",
    "nurture": "Nurture", "closed_lost": "Closed lost", "follow_up_due": "Follow-up due", "opted_out": "Opted out",
}

# Estimated manual minutes each agent saves (shown as an estimate in the UI).
MINUTES_SAVED = {"research": 7, "qualify": 3, "contacts": 4, "personalize": 5, "reply": 2, "schedule": 3, "crm": 1}


class TransitionError(Exception):
    pass


def check_transition(current: str, new: str) -> None:
    if new not in ALL_STATUSES:
        raise TransitionError(f"Unknown status '{new}'")
    if current == new:
        return
    if current in TERMINAL:
        raise TransitionError(f"Company has opted out; status cannot change to '{new}'")
    if new == "sent" and current != "approved" and current not in POST_OUTREACH:
        raise TransitionError("Cannot mark as sent: email has not been approved")
    if new == "approved" and current not in {"awaiting_approval", "approved"}:
        raise TransitionError(f"Cannot approve from status '{current}'")
    if current in POST_OUTREACH and new in PRE_OUTREACH and new not in {"awaiting_approval", "failed"}:
        raise TransitionError(f"Cannot move a contacted company back to '{new}'")


def transition(company_id: int, new: str, reason: str, *, agent: str = "orchestrator",
               run_id: int | None = None, task_id: int | None = None, next_action: str | None = None) -> None:
    company = db.one("SELECT status FROM companies WHERE id = ?", (company_id,))
    if not company:
        raise TransitionError("Company not found")
    current = company["status"]
    check_transition(current, new)
    fields: dict[str, Any] = {"status": new, "updated_at": db.now_iso()}
    if next_action is not None:
        fields["next_action"] = next_action
    if current != new:
        fields["silent_since"] = None
    if new != "failed":
        fields["failed_stage"] = None
        fields["last_error"] = None
    db.update("companies", company_id, fields)
    if current != new:
        db.log_event(agent, "transition", f"{STATUS_LABELS.get(current, current)} → {STATUS_LABELS.get(new, new)}: {reason}",
                     company_id=company_id, run_id=run_id, task_id=task_id, detail={"from": current, "to": new})


# ---------------------------------------------------------------- agents API

class Cancelled(Exception):
    pass


class AgentFailure(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class AgentResult:
    summary: str
    output: dict = field(default_factory=dict)
    next: list[tuple[str, dict]] = field(default_factory=list)


class AgentContext:
    def __init__(self, task: dict):
        self.task = task
        self.task_id: int = task["id"]
        self.run_id: int | None = task["run_id"]
        self.company_id: int | None = task["company_id"]
        self.agent: str = task["agent"]
        self.input: dict = db.loads(task["input_json"], {}) or {}

    def log(self, kind: str, summary: str, detail: Any = None) -> None:
        db.log_event(self.agent, kind, summary, company_id=self.company_id, run_id=self.run_id,
                     task_id=self.task_id, detail=detail)

    def tool(self, name: str, fn: Callable[[], Any], describe: Callable[[Any], str] | None = None) -> Any:
        """Run a tool call and record it (and its result) in the activity log."""
        self.check_cancel()
        started = time.perf_counter()
        try:
            result = fn()
        except Exception as exc:
            self.log("tool", f"{name} failed: {problems.redact(str(exc))}", {"tool": name, "ok": False})
            raise
        ms = int((time.perf_counter() - started) * 1000)
        text = describe(result) if describe else "ok"
        self.log("tool", f"{name} → {text}", {"tool": name, "ok": True, "ms": ms})
        return result

    def check_cancel(self) -> None:
        if db.scalar("SELECT cancel_requested FROM tasks WHERE id = ?", (self.task_id,)):
            raise Cancelled()

    def company(self) -> dict:
        row = db.one("SELECT * FROM companies WHERE id = ?", (self.company_id,))
        if not row:
            raise AgentFailure("Company no longer exists", retryable=False)
        return row

    def transition(self, status: str, reason: str, next_action: str | None = None) -> None:
        transition(self.company_id, status, reason, agent=self.agent, run_id=self.run_id,
                   task_id=self.task_id, next_action=next_action)


AgentFn = Callable[[AgentContext], AgentResult]
AGENTS: dict[str, AgentFn] = {}

AGENT_LABELS = {
    "discovery": "Discovery", "research": "Company Research", "qualify": "ICP Qualification",
    "contacts": "Contact Discovery", "personalize": "Personalization", "approval": "Human Approval",
    "outreach": "Outreach", "reply": "Reply Intelligence", "schedule": "Scheduling", "crm": "CRM",
    "learning": "Learning & Memory", "orchestrator": "Orchestrator",
}

# Status a company is put in while an agent works on it, and the stage to retry from.
WORKING_STATUS = {"research": "researching", "qualify": "qualifying", "contacts": "finding_contact", "personalize": "drafting"}


def register(name: str):
    def deco(fn: AgentFn) -> AgentFn:
        AGENTS[name] = fn
        return fn
    return deco


# ---------------------------------------------------------------- queue

ACTIVE = ("queued", "running")


def enqueue(agent: str, company_id: int | None = None, run_id: int | None = None, input: dict | None = None,
            max_attempts: int = 3, dedupe: bool = True) -> int:
    """Queue agent work. Idempotent: an identical active task is reused."""
    if dedupe and company_id is not None:
        existing = db.one(
            "SELECT id FROM tasks WHERE company_id = ? AND agent = ? AND status IN ('queued','running') "
            "AND COALESCE(input_json,'') = COALESCE(?, '')",
            (company_id, agent, db.dumps(input) if input else None))
        if existing:
            return existing["id"]
    return db.insert("tasks", {
        "run_id": run_id, "company_id": company_id, "agent": agent, "status": "queued", "attempts": 0,
        "max_attempts": max_attempts, "input_json": db.dumps(input) if input else None, "created_at": db.now_iso(),
    })


def claim_next(ignore_backoff: bool = False) -> dict | None:
    # Copying to the CRM comes after work a person is waiting for.
    # One atomic statement: pick the oldest eligible queued task and mark it running only if it is still queued.
    # Safe across threads and across server instances sharing one database (no read-then-write gap).
    now = db.now_iso()
    # Paused by the Growth Lead: the settings row is checked in the same statement, so nothing slips through.
    gate = " AND NOT EXISTS (SELECT 1 FROM settings WHERE key = 'agent_paused')"
    # Work waiting for a failing service keeps its time even when a test asks to skip ordinary retry delays.
    due = " AND (next_attempt_at IS NULL OR next_attempt_at <= ?" + (" OR waiting_on IS NULL)" if ignore_backoff else ")")
    params = (now, now)
    rows = db.q(
        "UPDATE tasks SET status = 'running', attempts = attempts + 1, started_at = ?, error = NULL, waiting_on = NULL "
        f"WHERE id = (SELECT id FROM tasks WHERE status = 'queued'{due}{gate} ORDER BY (agent = 'crm'), id LIMIT 1) AND status = 'queued' "
        "RETURNING id", params)  # read every row so the statement always completes and releases its lock
    return db.one("SELECT * FROM tasks WHERE id = ?", (rows[0]["id"],)) if rows else None


def execute(task: dict) -> None:
    ctx = AgentContext(task)
    fn = AGENTS.get(task["agent"])
    t0 = time.perf_counter()
    llm.set_work(task["agent"], task["company_id"])

    def elapsed() -> int:
        return int((time.perf_counter() - t0) * 1000)
    try:
        if fn is None:
            raise AgentFailure(f"No agent registered for '{task['agent']}'", retryable=False)
        result = fn(ctx)
        ctx.check_cancel()
    except Cancelled:
        db.update("tasks", task["id"], {"status": "cancelled", "finished_at": db.now_iso(), "summary": "Cancelled",
                                        "duration_ms": elapsed()})
        ctx.log("run", "Task cancelled by user")
        if task["company_id"] and task["agent"] in WORKING_STATUS:
            try:
                transition(task["company_id"], "cancelled", "run cancelled", agent=task["agent"], run_id=task["run_id"],
                           next_action="Resume pipeline")
            except TransitionError:
                pass
        _refresh_run(task["run_id"])
        return
    except Exception as exc:  # noqa: BLE001 - every failure must be recorded, never lost
        db.update("tasks", task["id"], {"duration_ms": elapsed()})
        _handle_failure(task, ctx, exc)
        _refresh_run(task["run_id"])
        return

    db.update("tasks", task["id"], {"status": "succeeded", "finished_at": db.now_iso(), "duration_ms": elapsed(),
                                    "summary": result.summary[:500], "output_json": db.dumps(result.output)})
    for agent, payload in result.next:
        enqueue(agent, company_id=task["company_id"], run_id=task["run_id"], input=payload or None)
    _refresh_run(task["run_id"])


def _handle_failure(task: dict, ctx: AgentContext, exc: Exception) -> None:
    retryable = getattr(exc, "retryable", True)
    attempts = task["attempts"]
    message = problems.redact(str(exc) or exc.__class__.__name__)
    service = problems.held_by(exc)
    if service:
        _hold(task, ctx, service)
        return
    cause = next((e for e in (exc, exc.__cause__) if getattr(e, "service", None) == "web" and getattr(e, "kind", None) in problems.SERVICE_KINDS), None)
    if cause and (not retryable or attempts >= task["max_attempts"]):
        problems.record("web", cause.kind, message, task["agent"])
    if retryable and attempts < task["max_attempts"]:
        delay = 2 ** attempts
        next_at = (datetime.now(timezone.utc) + timedelta(seconds=delay)).replace(microsecond=0).isoformat()
        db.update("tasks", task["id"], {"status": "queued", "error": message, "next_attempt_at": next_at})
        ctx.log("retry", f"Attempt {attempts} failed ({message}); retrying in {delay}s",
                {"attempt": attempts, "error": message})
        return
    db.update("tasks", task["id"], {"status": "failed", "error": message, "finished_at": db.now_iso(),
                                    "summary": f"Failed: {message}"[:500]})
    ctx.log("error", f"Failed after {attempts} attempt(s): {message}",
            {"error": message, "trace": traceback.format_exception_only(type(exc), exc)[-1].strip()})
    if task["company_id"]:
        company = db.one("SELECT status FROM companies WHERE id = ?", (task["company_id"],))
        if company and company["status"] in PRE_OUTREACH and task["agent"] in WORKING_STATUS:
            try:
                transition(task["company_id"], "failed", f"{AGENT_LABELS.get(task['agent'], task['agent'])} failed",
                           agent=task["agent"], run_id=task["run_id"], next_action="Retry")
                db.update("companies", task["company_id"], {"failed_stage": task["agent"], "last_error": message})
            except TransitionError:
                pass
        else:
            db.update("companies", task["company_id"], {"last_error": message})


def _hold(task: dict, ctx: AgentContext, service: str) -> None:
    """The service is down, not the company: put the step back in the queue until the service is tried again. It keeps
    its attempt, the company keeps its stage, and every other step carries on."""
    p = problems.open_for(service)
    again = (p or {}).get("retry_at") or db.now_iso()
    name = problems.NAMES.get(service, service)
    db.update("tasks", task["id"], {"status": "queued", "waiting_on": service, "next_attempt_at": again,
                                    "attempts": max(0, task["attempts"] - 1), "error": f"Waiting for {name}"})
    if not ctx.input.get("_held"):
        ctx.log("retry", f"Waiting for {name}; this step resumes by itself when it works again", {"service": service})
    if task["company_id"] and task["agent"] in WORKING_STATUS:
        db.update("companies", task["company_id"], {"next_action": f"Waiting for {name}"})


def _refresh_run(run_id: int | None) -> None:
    if not run_id:
        return
    run = db.one("SELECT status, source, summary_json FROM runs WHERE id = ?", (run_id,))
    if not run or run["status"] not in ("running",):
        return
    if run["source"] == "finder" and (db.loads(run["summary_json"], {}) or {}).get("searching"):
        return  # the company search is between rounds; it closes its own run when it stops searching
    if run["source"] in ("manual", "csv"):
        from app.agents import finder
        finder.release_batch(run_id)
    # steps waiting for a failing service finish on their own later: they must not keep the whole run open
    active = db.scalar("SELECT COUNT(*) FROM tasks WHERE run_id = ? AND status IN ('queued','running') AND waiting_on IS NULL", (run_id,))
    if active:
        return
    failed = db.scalar("SELECT COUNT(*) FROM tasks WHERE run_id = ? AND status = 'failed'", (run_id,))
    db.update("runs", run_id, {"status": "completed_with_errors" if failed else "completed", "finished_at": db.now_iso()})
    db.log_event("orchestrator", "run", f"Run #{run_id} finished" + (f" with {failed} failed task(s)" if failed else ""),
                 run_id=run_id)


def create_run(kind: str, source: str, summary: dict | None = None) -> int:
    run_id = db.insert("runs", {"kind": kind, "source": source, "status": "running",
                                "summary_json": db.dumps(summary or {}), "created_at": db.now_iso()})
    return run_id


def cancel_run(run_id: int) -> dict:
    run = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
    if not run:
        raise LookupError("Run not found")
    if run["status"] != "running":
        return {"cancelled_tasks": 0, "status": run["status"]}
    queued = db.q("SELECT id, company_id, agent FROM tasks WHERE run_id = ? AND status = 'queued'", (run_id,))
    for t in queued:
        db.update("tasks", t["id"], {"status": "cancelled", "finished_at": db.now_iso(), "summary": "Cancelled before start"})
        if t["company_id"] and t["agent"] in WORKING_STATUS:
            try:
                transition(t["company_id"], "cancelled", "run cancelled", run_id=run_id, next_action="Resume pipeline")
            except TransitionError:
                pass
    db.execute("UPDATE tasks SET cancel_requested = 1 WHERE run_id = ? AND status = 'running'", (run_id,))
    db.update("runs", run_id, {"status": "cancelled", "finished_at": db.now_iso()})
    db.log_event("orchestrator", "run", f"Run #{run_id} cancelled ({len(queued)} queued task(s) stopped)", run_id=run_id)
    return {"cancelled_tasks": len(queued), "status": "cancelled"}


def retry_task(task_id: int) -> int:
    task = db.one("SELECT * FROM tasks WHERE id = ?", (task_id,))
    if not task:
        raise LookupError("Task not found")
    if task["status"] not in ("failed", "cancelled"):
        raise TransitionError("Only failed or cancelled tasks can be retried")
    if task["company_id"]:
        resume_company(task["company_id"], stage=task["agent"], input=db.loads(task["input_json"], None))
        return task["company_id"]
    new_id = enqueue(task["agent"], None, task["run_id"], db.loads(task["input_json"], None))
    return new_id


def withdraw_drafts(company_id: int, status: str) -> None:
    """Take back a first email that waits for approval, because the company is about to leave that stage.
    One conditional UPDATE, so an email that is already being sent is never pulled from under the send."""
    if status not in ("awaiting_approval", "approved"):
        return
    if not db.q("UPDATE drafts SET status = 'superseded', approved_hash = NULL, approved_at = NULL, updated_at = ? "
                "WHERE company_id = ? AND status IN ('draft','approved') RETURNING id", (db.now_iso(), company_id)):
        raise TransitionError("The email is being sent right now, so it can't be taken back")


def resume_company(company_id: int, stage: str | None = None, input: dict | None = None) -> int:
    """Re-queue the pipeline for a company from a stage (default: where it stopped)."""
    company = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    if not company:
        raise LookupError("Company not found")
    if company["opted_out"]:
        raise TransitionError("Company has opted out")
    if stage is None:
        stage = company["failed_stage"] or _stage_for_status(company["status"])
    if stage in WORKING_STATUS and company["status"] in POST_OUTREACH:
        raise TransitionError("Outreach already sent; research stages cannot be re-run")
    if stage in WORKING_STATUS and not (input or {}).get("draft_id"):
        withdraw_drafts(company_id, company["status"])  # a new draft is on its way, so the old one must not be sent
    run_id = create_run("pipeline", "resume", {"company_id": company_id, "stage": stage})
    db.log_event("orchestrator", "run", f"Pipeline resumed at {AGENT_LABELS.get(stage, stage)}",
                 company_id=company_id, run_id=run_id)
    return enqueue(stage, company_id=company_id, run_id=run_id, input=input)


def _stage_for_status(status: str) -> str:
    return {"new": "research", "researching": "research", "qualifying": "qualify", "needs_review": "research",
            "finding_contact": "contacts", "contact_missing": "contacts", "qualified": "contacts", "drafting": "personalize",
            "rejected": "personalize", "cancelled": "research", "failed": "research", "disqualified": "research"
            }.get(status, "research")


def mark_unconfirmed(draft_id: int, company_id: int, why: str) -> None:
    db.update("drafts", draft_id, {"status": "unconfirmed", "updated_at": db.now_iso()})
    db.update("companies", company_id, {"next_action": "Check if the email went out"})
    db.log_event("outreach", "warning", f"Not certain that email #{draft_id} was sent: {why}. It will not be sent again by itself",
                 company_id=company_id, detail={"draft_id": draft_id, "unconfirmed": True})


def recover_interrupted() -> int:
    """Re-queue tasks that were running when the process stopped.

    With one local database, anything still 'running' at startup belonged to the process that died, so all of it
    is recovered. With a shared database (several server instances), another instance may be running those tasks
    right now, so only work that has been stuck long enough to be clearly abandoned is recovered."""
    from datetime import datetime, timedelta, timezone
    shared = config.settings.shared_db
    task_cut = (datetime.now(timezone.utc) - timedelta(minutes=10)).replace(microsecond=0).isoformat() if shared else None
    run_cut = (datetime.now(timezone.utc) - timedelta(minutes=15)).replace(microsecond=0).isoformat() if shared else None
    for run in db.q("SELECT id, summary_json, created_at, held_at FROM runs WHERE source = 'finder' AND status = 'running'"):
        if run_cut and max(run["created_at"] or "", run["held_at"] or "") > run_cut:
            continue  # recent: probably still searching on another instance
        summary = db.loads(run["summary_json"], {}) or {}
        if summary.get("searching"):  # its search thread died with the old process: close it instead of hanging
            summary.update(searching=False, phase="Stopped: the server restarted", error="The server restarted mid-search. Start a new search.")
            db.update("runs", run["id"], {"status": "completed_with_errors", "finished_at": db.now_iso(),
                                          "summary_json": db.dumps(summary)})
    # An email that was on its way out when the server stopped may or may not have been delivered. Never send it again
    # by itself: the Growth Lead checks and says which it was.
    for d in db.q("SELECT id, company_id, updated_at FROM drafts WHERE status = 'sending'"):
        if not task_cut or (d["updated_at"] or "") <= task_cut:
            mark_unconfirmed(d["id"], d["company_id"], "the server stopped while it was being sent")
    rows = db.q("SELECT id, company_id, run_id, agent, started_at FROM tasks WHERE status = 'running'")
    rows = [r for r in rows if not task_cut or (r["started_at"] or "") <= task_cut]
    for r in rows:
        db.update("tasks", r["id"], {"status": "queued", "next_attempt_at": None})
        db.log_event(r["agent"], "retry", "Task re-queued after restart (resumed)", company_id=r["company_id"],
                     run_id=r["run_id"], task_id=r["id"])
    return len(rows)


ABANDONED = 3  # minutes: no request on the host lives longer (maxDuration in vercel.json), so a step older than this has no one doing it


def requeue_abandoned() -> int:
    """The host can stop an instance in the middle of a step, and with a shared database nobody noticed until the next
    start: a search then waited minutes for steps no one was doing. Each one is taken back once, in one statement."""
    # scored after its batch had picked the best, or the search was stopped: nothing will come for it by itself
    db.execute("UPDATE companies SET next_action = ? WHERE status = 'qualified' AND next_action = 'Waiting for the shortlist' AND NOT EXISTS "
               "(SELECT 1 FROM tasks t JOIN runs r ON r.id = t.run_id WHERE t.company_id = companies.id AND r.status = 'running')",
               (f"Outside the top {config.TOP_PICKS}: use Find contact if you want it",))
    if not config.settings.shared_db:
        return 0  # one local process: whatever is running really is running
    cut = (datetime.now(timezone.utc) - timedelta(minutes=ABANDONED)).replace(microsecond=0).isoformat()
    lost = db.q("SELECT id, attempts, max_attempts, started_at FROM tasks WHERE status = 'running' AND started_at <= ?", (cut,))
    n = 0
    for t in lost:
        out = t["attempts"] >= t["max_attempts"]
        rows = db.q("UPDATE tasks SET status = ?, error = 'The server stopped during this step', next_attempt_at = NULL, finished_at = ? "
                    "WHERE id = ? AND status = 'running' AND started_at = ? RETURNING company_id, run_id, agent",
                    ("failed" if out else "queued", db.now_iso() if out else None, t["id"], t["started_at"]))
        for r in rows:
            n += 1
            db.log_event(r["agent"], "error" if out else "retry", "This step kept stopping. Press Retry on the company" if out else "The server stopped during this step; it starts again",
                         company_id=r["company_id"], run_id=r["run_id"], task_id=t["id"])
            if out:
                if r["company_id"] and r["agent"] in WORKING_STATUS:
                    try:
                        transition(r["company_id"], "failed", "the step kept stopping", agent=r["agent"], run_id=r["run_id"], next_action="Retry")
                        db.update("companies", r["company_id"], {"failed_stage": r["agent"], "last_error": "The server stopped during this step"})
                    except TransitionError:
                        pass
                _refresh_run(r["run_id"])
    return n


def run_until_idle(max_tasks: int = 1000, ignore_backoff: bool = True) -> int:
    """Process the queue synchronously (used by tests and the CLI)."""
    done = 0
    while done < max_tasks:
        task = claim_next(ignore_backoff=ignore_backoff)
        if not task:
            break
        execute(task)
        done += 1
    return done


# ---------------------------------------------------------------- background worker

# On a serverless host only an instance with an open request really runs; the others are paused, threads included.
# A paused instance that has just taken steps leaves them frozen, so there a worker takes steps only while a request
# holds this instance awake, and that request stays open until the steps it took are done.
_awake = 0      # requests holding this instance awake right now
searches = 0    # company searches running on this instance: a request stays open for them, or they would freeze half way
_in_hand = 0    # steps this instance is doing right now
_awake_lock = threading.Lock()


def stay_awake(seconds: float, more: Callable[[], bool], limit: float = 170, search_limit: float = 130) -> None:
    """Keep this instance running for `seconds` while there is `more` to do, and longer while it runs a company search.
    `search_limit` leaves its last steps time to finish before the host cuts the request off."""
    global _awake
    start = time.monotonic()
    with _awake_lock:
        _awake += 1
    try:
        while time.monotonic() - start < (search_limit if searches else seconds) and more():
            time.sleep(0.5)
    finally:
        with _awake_lock:
            _awake -= 1
    while _in_hand and not _awake and time.monotonic() - start < limit:
        time.sleep(0.2)


def _take() -> dict | None:
    """The next step, counted as in hand from before it is taken, so the instance cannot fall asleep in between."""
    global _in_hand
    with _awake_lock:
        if config.settings.serverless and not _awake:
            return None
        _in_hand += 1
    task = None
    try:
        task = claim_next()
        return task
    finally:
        if task is None:
            _done()


def _done() -> None:
    global _in_hand
    with _awake_lock:
        _in_hand -= 1


class Worker:
    def __init__(self, threads: int = 2):
        self.threads = max(1, threads)
        self._stop = threading.Event()
        self._pool: list[threading.Thread] = []
        self._last_sweep = 0.0

    def start(self) -> None:
        recover_interrupted()
        for i in range(self.threads):
            t = threading.Thread(target=self._loop, name=f"agent-worker-{i}", daemon=True)
            t.start()
            self._pool.append(t)

    def stop(self) -> None:
        self._stop.set()
        for t in self._pool:
            t.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                task = _take()
                if task:
                    try:
                        execute(task)
                    finally:
                        _done()
                    continue
                if threading.current_thread().name.endswith("-0") and time.time() - self._last_sweep > 30:
                    self._last_sweep = time.time()
                    requeue_abandoned()
                    from app.agents import controls, followups
                    if not controls.paused():
                        followups.work()
                        controls.run_morning()
                        from app.integrations import mailbox
                        if mailbox.configured():
                            mailbox.check()
            except Exception:  # keep the worker alive; errors are recorded per task
                traceback.print_exc()
            self._stop.wait(0.4)
