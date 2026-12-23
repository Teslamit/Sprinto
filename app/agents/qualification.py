"""ICP Qualification Agent.

Per-criterion verdicts (met / partial / not_met / unknown) come from Groq
when configured, or from rules otherwise. Either way:
* a "met"/"partial" verdict must cite stored evidence, or it is downgraded to
  "unknown" (no unsupported claims);
* the score, decision and confidence are computed deterministically from the
  verdicts and the configurable rubric, so the Growth Lead can always see
  exactly why a company made (or missed) the shortlist.
"""
from __future__ import annotations

from app import config, db
from app import orchestrator as orch
from app.llm import LLMError, get_llm, obj

DEFAULT_RUBRIC = {
    "threshold": 65,
    "ask_from": 40,  # from here up to the pass mark the Growth Lead decides; below it the company is dropped
    "review_unknown_share": 0.4,
    "criteria": [
        {"id": "b2b_saas", "label": "B2B SaaS business", "weight": 25, "required": True, "signals": ["saas", "b2b"],
         "description": "Sells software on subscription to businesses."},
        {"id": "funding", "label": "Series A–C funding", "weight": 15, "required": False, "signals": ["funding"],
         "stages": ["Series A", "Series B", "Series C"], "description": "Growth-stage company with budget and urgency."},
        {"id": "enterprise", "label": "Enterprise customer exposure", "weight": 20, "required": False,
         "signals": ["enterprise"], "description": "Sells to, or is moving up to, enterprise buyers."},
        {"id": "compliance_pressure", "label": "Security & compliance pressure", "weight": 20, "required": False,
         "signals": ["compliance", "audit_prep", "security_review"], "dampeners": ["mature_compliance"],
         "description": "Frameworks mentioned, audits in progress, security reviews from buyers."},
        {"id": "expansion", "label": "Enterprise or market expansion", "weight": 10, "required": False,
         "signals": ["expansion", "hiring_sales"], "description": "New markets, new enterprise plans, enterprise sales hiring."},
        {"id": "hiring", "label": "Security / compliance hiring", "weight": 10, "required": False, "signals": ["hiring"],
         "description": "Hiring GRC, security or compliance roles."},
    ],
}

POINTS = {"met": 1.0, "partial": 0.5, "not_met": 0.0, "unknown": 0.0}
STATUSES = ["met", "partial", "not_met", "unknown"]


def get_rubric() -> dict:
    return db.get_setting("icp_rubric", DEFAULT_RUBRIC)


def validate_rubric(rubric: dict) -> dict:
    if not isinstance(rubric, dict) or not isinstance(rubric.get("criteria"), list) or not rubric["criteria"]:
        raise ValueError("Rubric needs at least one criterion")
    threshold = rubric.get("threshold")
    if not isinstance(threshold, (int, float)) or not 0 <= threshold <= 100:
        raise ValueError("Threshold must be between 0 and 100")
    ids = set()
    for c in rubric["criteria"]:
        if not c.get("id") or not c.get("label"):
            raise ValueError("Each criterion needs an id and a label")
        if c["id"] in ids:
            raise ValueError(f"Duplicate criterion id '{c['id']}'")
        ids.add(c["id"])
        if not isinstance(c.get("weight"), (int, float)) or c["weight"] < 0:
            raise ValueError(f"Criterion '{c['id']}' needs a non-negative weight")
        c.setdefault("signals", [])
        c["required"] = bool(c.get("required"))
    if sum(c["weight"] for c in rubric["criteria"]) <= 0:
        raise ValueError("Total weight must be positive")
    rubric.setdefault("review_unknown_share", 0.4)
    ask = rubric.setdefault("ask_from", DEFAULT_RUBRIC["ask_from"])
    if not isinstance(ask, (int, float)) or not 0 <= ask <= 100:
        raise ValueError("The score to ask you from must be between 0 and 100")
    return rubric


def rule_verdicts(rubric: dict, company: dict, evidence: list[dict]) -> list[dict]:
    by_cat: dict[str, list[dict]] = {}
    for e in evidence:
        if e["kind"] == "fact":
            by_cat.setdefault(e["category"], []).append(e)
    out = []
    for c in rubric["criteria"]:
        ev = [e for s in c.get("signals", []) for e in by_cat.get(s, [])]
        ids = [e["id"] for e in ev][:5]
        if c["id"] == "b2b_saas":
            saas, b2b = company.get("is_saas"), company.get("is_b2b")
            if saas == 1 and b2b == 1:
                status, note = "met", "SaaS pricing/product and business buyers both evidenced"
            elif saas == 0 or b2b == 0:
                status = "not_met"
                note = "Evidence points to a non-SaaS or consumer business" + \
                       ("" if not (by_cat.get("consumer") or by_cat.get("services")) else "")
                ids = [e["id"] for e in by_cat.get("consumer", []) + by_cat.get("services", [])][:5] or ids
            elif saas == 1 or b2b == 1:
                status, note = "partial", "Only one of SaaS / B2B is evidenced"
            else:
                status, note = "unknown", "Website does not say what the business sells or to whom"
        elif c["id"] == "funding" or c.get("stages"):
            stage = company.get("funding_stage")
            if stage and stage in c.get("stages", []):
                status, note = "met", f"{stage} is in the target range"
            elif stage:
                status, note = "not_met", f"{stage} is outside the target range ({', '.join(c.get('stages', []))})"
            else:
                status, note = "unknown", "No funding information found"
        else:
            damp = [e for s in c.get("dampeners", []) for e in by_cat.get(s, [])]
            strong = any(e["confidence"] >= 0.85 for e in ev)
            if damp and ev:
                status, note = "partial", "Signals present, but an established GRC function lowers the need"
                ids = ids + [e["id"] for e in damp][:2]
            elif len(ev) >= 2 or (ev and strong):
                status, note = "met", f"{len(ev)} supporting fact(s)"
            elif ev:
                status, note = "partial", "One weaker supporting fact"
            else:
                status, note = "unknown", "No evidence on the website"
        out.append({"id": c["id"], "status": status, "evidence_ids": ids if status != "unknown" else [], "note": note})
    return out


def score(rubric: dict, verdicts: list[dict]) -> dict:
    vmap = {v["id"]: v for v in verdicts}
    total = sum(c["weight"] for c in rubric["criteria"])
    points = sum(c["weight"] * POINTS[vmap[c["id"]]["status"]] for c in rubric["criteria"])
    unknown_w = sum(c["weight"] for c in rubric["criteria"] if vmap[c["id"]]["status"] == "unknown")
    value = round(100 * points / total, 1)
    confidence = round(1 - unknown_w / total, 2)
    required_fail = [c for c in rubric["criteria"] if c.get("required") and vmap[c["id"]]["status"] == "not_met"]
    if required_fail:
        decision = "disqualified"
        reason = "Fails a required criterion: " + ", ".join(c["label"] for c in required_fail)
    elif value >= rubric["threshold"]:
        decision = "qualified"
        reason = f"Score {value:g} meets the {rubric['threshold']} threshold"
    elif unknown_w / total >= rubric.get("review_unknown_share", 0.4):
        decision = "needs_review"
        reason = f"Not enough public information: {round(100 * unknown_w / total)}% of the rubric weight is unknown"
    elif value >= rubric.get("ask_from", DEFAULT_RUBRIC["ask_from"]):
        decision = "needs_review"
        reason = f"Score {value:g} is close to the {rubric['threshold']} threshold, so you decide"
    else:
        decision = "disqualified"
        reason = f"Score {value:g} is below the {rubric['threshold']} threshold"
    missing = [c["label"] for c in rubric["criteria"] if vmap[c["id"]]["status"] == "unknown"]
    return {"score": value, "decision": decision, "confidence": confidence, "reason": reason, "missing": missing}


def compose_rationale(rubric: dict, verdicts: list[dict], result: dict) -> str:
    labels = {c["id"]: c["label"] for c in rubric["criteria"]}
    met = [labels[v["id"]] for v in verdicts if v["status"] == "met"]
    partial = [labels[v["id"]] for v in verdicts if v["status"] == "partial"]
    failed = [labels[v["id"]] for v in verdicts if v["status"] == "not_met"]
    parts = [result["reason"] + "."]
    if met:
        parts.append("Met: " + ", ".join(met) + ".")
    if partial:
        parts.append("Partly met: " + ", ".join(partial) + ".")
    if failed:
        parts.append("Not met: " + ", ".join(failed) + ".")
    if result["missing"]:
        parts.append("Unknown: " + ", ".join(result["missing"]) + ".")
    return " ".join(parts)


SYSTEM = ("You are the ICP qualification analyst for Sprinto (compliance automation for SaaS companies). Judge each "
          "rubric criterion strictly from the numbered evidence. Use 'unknown' when evidence is absent — absence "
          "on a website is not proof a criterion is unmet. Cite evidence ids for every met/partial/not_met verdict.")


def _llm_verdicts(ctx, rubric, company, evidence) -> tuple[list[dict], str] | None:
    llm = get_llm()
    if not llm.available:
        return None
    schema = obj({
        "verdicts": {"type": "array", "items": obj({
            "id": {"type": "string", "enum": [c["id"] for c in rubric["criteria"]]},
            "status": {"type": "string", "enum": STATUSES},
            "evidence_ids": {"type": "array", "items": {"type": "integer"}},
            "note": {"type": "string"},
        })},
        "summary": {"type": "string"},
    })
    crit = "\n".join(f"- {c['id']}: {c['label']} — {c.get('description', '')}"
                     + (f" Target stages: {', '.join(c['stages'])}." if c.get("stages") else "")
                     + (" (required)" if c.get("required") else "") for c in rubric["criteria"])
    ev = "\n".join(f"[{e['id']}] {e['kind']}/{e['category']}: {e['claim']}" + (f" — \"{e['snippet']}\"" if e["snippet"] else "")
                   for e in evidence)
    prompt = (f"Company: {company['name']} ({company['domain']}). Business model: {company.get('business_model')}. "
              f"Funding: {company.get('funding_stage') or 'unknown'}.\n\nRubric:\n{crit}\n\nEvidence:\n{ev or '(none)'}\n\n"
              "Return one verdict per criterion and a one-sentence summary.")
    try:
        data = ctx.tool(f"Groq ({llm.name}): judge ICP criteria",
                        lambda: llm.json(system=SYSTEM, prompt=prompt, schema=schema, effort="low", max_tokens=3000),
                        lambda r: f"{len(r.get('verdicts', []))} verdicts")
    except LLMError as exc:
        ctx.log("warning", f"LLM qualification unavailable ({exc}); using rules engine")
        return None
    valid_ids = {e["id"] for e in evidence}
    got = {v["id"]: v for v in data.get("verdicts", []) if v.get("status") in STATUSES}
    if set(got) != {c["id"] for c in rubric["criteria"]}:
        ctx.log("warning", "Model verdicts did not cover every criterion; using rules engine")
        return None
    out, downgraded = [], 0
    for c in rubric["criteria"]:
        v = got[c["id"]]
        ids = [i for i in v.get("evidence_ids", []) if i in valid_ids][:6]
        status = v["status"]
        if status in ("met", "partial", "not_met") and not ids:
            status, downgraded = "unknown", downgraded + 1
        out.append({"id": c["id"], "status": status, "evidence_ids": ids, "note": (v.get("note") or "")[:240]})
    if downgraded:
        ctx.log("warning", f"{downgraded} verdict(s) cited no valid evidence and were downgraded to 'unknown'")
    return out, (data.get("summary") or "")[:300]


def _held_for_shortlist(run_id: int | None) -> bool:
    """A batch is scored as a whole before anybody is looked up, so the best are picked from all of it."""
    run = db.one("SELECT source, summary_json FROM runs WHERE id = ?", (run_id,)) if run_id else None
    if not run:
        return False
    return run["source"] == "finder" or (run["source"] in ("manual", "csv") and ((db.loads(run["summary_json"], {}) or {}).get("batch") or 0) > config.TOP_PICKS)


@orch.register("qualify")
def run(ctx: orch.AgentContext) -> orch.AgentResult:
    company = ctx.company()
    if company["status"] != "qualifying":
        ctx.transition("qualifying", "qualification started")
    rubric = get_rubric()
    evidence = db.q("SELECT * FROM evidence WHERE company_id = ? ORDER BY id", (company["id"],))

    llm_result = _llm_verdicts(ctx, rubric, company, evidence)
    if llm_result:
        verdicts, model_summary = llm_result
        engine = get_llm().name
    else:
        verdicts, model_summary, engine = rule_verdicts(rubric, company, evidence), "", "rules"
    result = score(rubric, verdicts)
    rationale = compose_rationale(rubric, verdicts, result)
    if model_summary:
        rationale += f" Analyst note: {model_summary}"

    labels = {c["id"]: c for c in rubric["criteria"]}
    criteria = [{**v, "label": labels[v["id"]]["label"], "weight": labels[v["id"]]["weight"],
                 "required": labels[v["id"]].get("required", False)} for v in verdicts]
    db.insert("qualifications", {
        "company_id": company["id"], "score": result["score"], "decision": result["decision"],
        "confidence": result["confidence"], "criteria_json": db.dumps(criteria), "missing_json": db.dumps(result["missing"]),
        "rationale": rationale, "engine": engine, "created_at": db.now_iso()})
    db.update("companies", company["id"], {"icp_score": result["score"], "icp_decision": result["decision"],
                                           "icp_confidence": result["confidence"], "updated_at": db.now_iso()})
    ctx.log("decision", f"ICP {result['decision'].replace('_', ' ')} — score {result['score']:g}/100, "
                        f"confidence {int(result['confidence'] * 100)}%. {result['reason']}",
            {"engine": engine, "criteria": [{k: c[k] for k in ('id', 'status')} for c in criteria]})

    nxt: list[tuple[str, dict]] = [("crm", {"reason": "qualification"})]
    if result["decision"] == "qualified" and _held_for_shortlist(ctx.run_id):
        # A search or a pasted list scores many companies to find the best few. Contact lookups cost Hunter credits, so
        # they wait until the search has picked its final shortlist (finder.release_shortlist).
        ctx.transition("qualified", "qualified: waiting for the final shortlist before looking up emails",
                       next_action="Waiting for the shortlist")
    elif result["decision"] == "qualified":
        ctx.transition("finding_contact", "qualified for outreach", next_action="Find decision-maker")
        nxt.insert(0, ("contacts", {}))
    elif result["decision"] == "needs_review":
        ctx.transition("needs_review", result["reason"], next_action="Review evidence and decide")
    else:
        ctx.transition("disqualified", result["reason"], next_action="Nothing to do: below your ICP bar")
    return orch.AgentResult(summary=f"{result['decision']} ({result['score']:g})", output=result, next=nxt)


def override(company_id: int, decision: str, note: str) -> None:
    """Human override of the ICP decision (recorded, never silent)."""
    if decision not in ("qualified", "disqualified"):
        raise ValueError("Decision must be 'qualified' or 'disqualified'")
    note = (note or "").strip()[:300]
    if len(note) < 3:
        raise ValueError("Say in a few words why you decided differently. The agent learns from the reason")
    company = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    if not company:
        raise LookupError("Company not found")
    allowed = {"needs_review", "disqualified", "contact_missing", "failed", "cancelled", "qualifying"}
    if decision == "disqualified":  # a person may still say no while the email waits; that email is withdrawn
        allowed |= {"qualified", "rejected", "awaiting_approval", "approved"}
    if company["status"] not in allowed:
        raise orch.TransitionError(f"Cannot override qualification while status is '{company['status']}'")
    if decision == "disqualified":
        orch.withdraw_drafts(company_id, company["status"])
    last = db.one("SELECT * FROM qualifications WHERE company_id = ? ORDER BY id DESC LIMIT 1", (company_id,))
    db.insert("qualifications", {
        "company_id": company_id, "score": last["score"] if last else 0, "decision": decision,
        "confidence": last["confidence"] if last else 0, "criteria_json": last["criteria_json"] if last else "[]",
        "missing_json": last["missing_json"] if last else "[]",
        "rationale": f"Overridden by Growth Lead: {note.rstrip('.')}." + (f" Previous: {last['rationale']}" if last else ""),
        "engine": "human", "overridden": 1, "created_at": db.now_iso()})
    db.update("companies", company_id, {"icp_decision": decision, "updated_at": db.now_iso()})
    db.log_event("approval", "approval", f"Growth Lead overrode ICP decision → {decision}" + (f": {note}" if note else ""),
                 company_id=company_id)
    if decision == "qualified":
        orch.transition(company_id, "finding_contact", "qualified by Growth Lead", agent="approval",
                        next_action="Find decision-maker")
        run_id = orch.create_run("pipeline", "override", {"company_id": company_id})
        orch.enqueue("contacts", company_id=company_id, run_id=run_id)
    else:
        orch.transition(company_id, "disqualified", "disqualified by Growth Lead", agent="approval",
                        next_action="Nothing to do: below your ICP bar")
    orch.enqueue("crm", company_id=company_id, input={"reason": "override"})
