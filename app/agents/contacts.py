"""Contact Discovery Agent.

Finds the person to email by climbing a ladder, one Hunter.io search per step:

    compliance owner -> security owner -> engineering leader -> CTO -> CEO / founder

Each step asks Hunter for people whose title contains that step's keywords. The first step that returns someone
with a usable email wins; if a step has nobody (or only juniors, or no email), the search moves one level up.
Hunter only counts a search that returns people, so empty steps are free. If every step is empty, one last search
looks for any executive. Seniority alone never decides: the most relevant owner comes first, the CEO last.
"""
from __future__ import annotations

import re

from app import config, db, demo_data, problems
from app import orchestrator as orch
from app.integrations import contacts as source

# A title only counts if it is a leadership role: "Security Engineer" or "Compliance Analyst" is not who we email.
LEADER = r"\b(ciso|cco|chief|head|director|manager|lead|vp|vice president|svp|evp|president|principal|founder|co-?founder|owner)\b"
JUNIOR = r"\b(intern|junior|associate|assistant|coordinator|analyst|specialist|trainee)\b"

# group, pattern the title must match, Hunter keywords for this step's search, label shown to the user
TIERS = [
    ("compliance", r"compliance|\bgrc\b|governance", "compliance,GRC", "compliance owner"),
    ("security", r"\bciso\b|security|infosec", "security,CISO", "security owner"),
    ("eng", r"engineering", "engineering", "engineering leader"),
    ("cto", r"\bcto\b|chief (technology|technical|product and technology)|technology officer", "CTO,Chief Technology Officer,Chief Technical Officer", "CTO"),
    ("ceo", r"\bceo\b|chief executive|founder", "CEO,Chief Executive Officer,Founder,Co-founder", "CEO or founder"),
]
LADDER = [t[0] for t in TIERS]
TIER = {t[0]: t for t in TIERS}
SMALL_TEAM = 50         # below this, nobody owns compliance yet: go straight to a founder
MAX_PEOPLE = 4          # at most this many named people are looked up one by one
MAX_PAID_SEARCHES = 2   # Hunter credits are limited: at most this many searches that return people, per company


def role_group(title: str) -> str | None:
    low = (title or "").lower()
    if not low or re.search(JUNIOR, low):
        return None
    for group, pattern, _, _ in TIERS:
        if re.search(pattern, low) and (group in ("cto", "ceo") or re.search(LEADER, low)):
            return group
    return None


def priority_order(company: dict, categories: set[str]) -> tuple[list[str], str]:
    """The ladder is the same for every company: relevant owner first, then up. A step with nobody in it costs
    nothing, so an early-stage company with no compliance or security owner simply falls through to engineering."""
    if company.get("employees") and company["employees"] < SMALL_TEAM:
        return ["ceo", "cto", "eng", "security", "compliance"], f"has about {company['employees']} people, so a founder still decides this"
    has_function = bool(categories & {"hiring", "audit_prep", "mature_compliance"}) or "security_review" in categories
    later_stage = (company.get("funding_stage") or "") in {"Series B", "Series C", "Series D", "Series E", "Series F"}
    if has_function or later_stage:
        return LADDER, "has an active security/compliance agenda, so the owner of compliance is the best first contact"
    return LADDER, "is early-stage, so the closest owner of security and SOC 2 readiness is the best first contact"


def ladder_search(ctx, domain: str, order: list[str]) -> tuple[list[source.RawContact], list[dict]]:
    """Climb the ladder against Hunter. Returns (usable people from the first step that has any, the steps tried)."""
    steps: list[dict] = []
    paid = 0
    for group in order:
        _, _, keywords, label = TIER[group]
        people = ctx.tool(f"Hunter search: {label}", lambda k=keywords: problems.call("hunter", "contacts", lambda: source.search_live(domain, job_titles=k)),
                          lambda r: f"{len(r)} people")
        paid += 1 if people else 0
        usable = [c for c in people if c.email and c.email_status not in ("invalid", "demo-invalid") and role_group(c.title) == group]
        steps.append({"step": label, "people": len(people), "usable": len(usable)})
        if usable:
            return usable, steps
        if paid >= MAX_PAID_SEARCHES:
            return [], steps
    # last resort: any executive, so a company is not left empty-handed while a leader with an email exists
    people = ctx.tool("Hunter search: any executive", lambda: problems.call("hunter", "contacts", lambda: source.search_live(domain, seniority="executive", department="executive,management,it")),
                      lambda r: f"{len(r)} people")
    usable = [c for c in people if c.email and c.email_status not in ("invalid", "demo-invalid")]
    steps.append({"step": "any executive", "people": len(people), "usable": len(usable)})
    return usable, steps


def _team(company: dict) -> list[source.RawContact]:
    """While every email goes to one fixed inbox, a company without a known address is written to as a team. Names read
    from its website are not used: such pages also name investors and customers, so that would be a guess."""
    if not config.FIXED_RECIPIENT:
        return []
    team = f"{company['name']} team"
    return [source.RawContact(name=team, first_name=team, title="No person found yet", email=config.FIXED_RECIPIENT, email_status="unverified",
                              profile_url=None, source="Team", confidence=0.0)]


def _out_of_reach(exc: Exception) -> str | None:
    """Why Hunter cannot answer for a long while (no searches left, or the key is refused). A short outage is waited out."""
    p = problems.open_for("hunter") if isinstance(exc, problems.ServicePaused) else None
    return p["message"] if p and p["kind"] in ("limit", "connection") else str(exc) if getattr(exc, "kind", None) in ("limit", "connection") else None


PERSON = r"[A-Z][a-z]+(?: [A-Z]\.?)?(?: (?:de|van|von|di|la))? [A-Z][A-Za-z'’-]+"
ROLE_WORDS = r"(?:Co-?[Ff]ounder(?: (?:and|&) (?:CEO|CTO|COO))?|Founder(?: (?:and|&) CEO)?|CEO|CTO|CISO|Chief [A-Z][a-z]+(?: [A-Z][a-z]+)? Officer|(?:VP|Head|Director) (?:of )?(?:Engineering|Security|Compliance))"
NAMED = [re.compile(rf"\b({PERSON})\s*(?:,|\||–|-|:|\n)\s*({ROLE_WORDS})\b"), re.compile(rf"\b({ROLE_WORDS})(?:,|:)?\s+({PERSON})\b")]
NOT_NAMES = re.compile(r"\b(The|Our|About|Contact|Read|Learn|More|Series|Meet|Team|Join|Get|New|San|United|Former|Chief|Head|Vice|Privacy|Terms)\b")


def named_people(text: str) -> list[tuple[str, str]]:
    """(name, title) for people a page introduces with their role, founders first."""
    out: dict[str, str] = {}
    for i, pattern in enumerate(NAMED):
        for m in pattern.finditer(text or ""):
            name, title = (m[1], m[2]) if i == 0 else (m[2], m[1])
            if not NOT_NAMES.search(name) and name not in out:
                out[name] = title
    order = {"ceo": 0, "cto": 1, "security": 2, "compliance": 2, "eng": 3}
    return sorted(out.items(), key=lambda p: order.get(role_group(p[1]) or "", 9))


def people_from_pages(ctx, company: dict) -> tuple[list[source.RawContact], list[str]]:
    """The email finder knows nobody by role: read the team page and the funding article for names, then ask for each
    person's address. Returns (people with a usable address, what happened with each one)."""
    from app.integrations import web
    texts = ctx.tool("Read the team page and the funding article", lambda: web.fetch_people_pages(company["domain"], company.get("article_link")),
                     lambda t: f"{len(t)} pages")
    people, seen = [], set()
    for text in [*texts, company.get("source_detail") or ""]:
        for name, title in named_people(text):
            if name not in seen:
                seen.add(name)
                people.append((name, title))
    found, notes = [], []
    for name, title in people[:MAX_PEOPLE]:
        first, last = name.split()[0], name.split()[-1]
        hit = ctx.tool(f"Hunter: address for {name}", lambda f=first, l=last: problems.call("hunter", "contacts", lambda: source.find_email(company["domain"], f, l)),
                       lambda r: "found" if r else "none")
        if hit:
            hit.name, hit.title = name, hit.title or title
            found.append(hit)
            notes.append(f"{name} ({title}) has an address")
            break
        notes.append(f"{name} ({title}) has no address, moved on")
    return found, notes


EMAIL_WEIGHT = {"verified": 1.0, "demo-verified": 1.0, "accept_all": 0.6, "demo-accept_all": 0.6,
                "unknown": 0.4, "demo-unknown": 0.4, "unverified": 0.3, "invalid": 0.0, "demo-invalid": 0.0}


def rank(raw: list[source.RawContact], order: list[str]) -> list[tuple[source.RawContact, float, str | None]]:
    out = []
    for c in raw:
        g = role_group(c.title)
        role_score = (len(order) - order.index(g)) / len(order) if g in order else 0.05
        score = 0.7 * role_score + 0.2 * EMAIL_WEIGHT.get(c.email_status, 0.3) + 0.1 * c.confidence
        out.append((c, round(score, 3), g))
    out.sort(key=lambda x: x[1], reverse=True)
    return out


def _no_source(ctx, exc: Exception) -> orch.AgentResult:
    ctx.log("decision", f"No contact source available: {exc}")
    ctx.transition("contact_missing", "no contact source", next_action="Add a contact manually")
    return orch.AgentResult(summary="No contact source", output={"reason": str(exc)})


@orch.register("contacts")
def run(ctx: orch.AgentContext) -> orch.AgentResult:
    company = ctx.company()
    if company["status"] != "finding_contact":
        ctx.transition("finding_contact", "contact discovery started")
    cats = {r["category"] for r in db.q("SELECT DISTINCT category FROM evidence WHERE company_id = ?", (company["id"],))}
    order, why_order = priority_order(company, cats)

    steps: list[dict] = []
    try:
        if demo_data.is_demo_domain(company["domain"]):
            raw, label = ctx.tool("Search contacts", lambda: source.find_contacts(company["domain"]),
                                  lambda r: f"{len(r[0])} people from {r[1]}")
        else:
            raw, steps = ladder_search(ctx, company["domain"], order)
            label = "Hunter.io"
            if not raw and sum(bool(s["people"]) for s in steps) < MAX_PAID_SEARCHES:
                article = db.one("SELECT link FROM articles WHERE company_id = ? ORDER BY id DESC LIMIT 1", (company["id"],))
                raw, looked = people_from_pages(ctx, {**company, "article_link": (article or {}).get("link")})
                steps.append({"step": "people named on the website or in the news", "people": len(looked), "usable": len(raw)})
                if looked:
                    ctx.log("decision", "Looked for people by name: " + "; ".join(looked), {"people": looked})
    except (source.ContactSourceError, problems.ServicePaused) as exc:
        away = str(exc) if isinstance(exc, source.ContactSourceUnavailable) else _out_of_reach(exc)
        raw = _team(company) if away else []
        if raw:
            label = "Hunter.io"
            ctx.log("decision", f"{away.rstrip('.')}. The email is written to the {raw[0].name} instead")
        elif isinstance(exc, problems.ServicePaused):
            raise
        elif isinstance(exc, source.ContactSourceUnavailable):
            return _no_source(ctx, exc)
        else:
            raise orch.AgentFailure(str(exc)) from exc

    usable = [c for c in raw if c.email and c.email_status not in ("invalid", "demo-invalid")]
    if not usable and _team(company) and not demo_data.is_demo_domain(company["domain"]):
        usable = _team(company)
        ctx.log("decision", f"Nobody with a work email was found at {company['domain']}. The email is written to the {usable[0].name} instead", {"steps": steps})
    if not usable:
        tried = ", ".join(f"{x['step']} ({x['people']})" for x in steps) or "the directory"
        ctx.log("decision", f"{label} returned no usable work emails for {company['domain']}. Steps tried: {tried}", {"steps": steps})
        ctx.transition("contact_missing", "no usable contacts", next_action="Add a contact manually")
        return orch.AgentResult(summary="No usable contacts")

    ranked = rank(usable, order)
    climb = ""
    if steps:
        won = next((i for i, x in enumerate(steps) if x["usable"]), len(steps) - 1)
        skipped = [x["step"] for x in steps[:won]]
        climb = (f" Found at step {won + 1} of the ladder ({steps[won]['step']})"
                 + (f"; nobody with a usable email as {', '.join(skipped)}." if skipped else "."))
    # Keep manually added contacts; replace previously discovered ones.
    db.execute("DELETE FROM contacts WHERE company_id = ? AND source != 'manual'", (company["id"],))
    manual_primary = db.one("SELECT id FROM contacts WHERE company_id = ? AND is_primary = 1", (company["id"],))
    primary_id = None
    for i, (c, score, group) in enumerate(ranked[:5]):
        is_primary = i == 0 and not manual_primary
        reason = ("No person with a work email was found, so the email greets the team." if c.source == "Team" else f"{c.title} — best match because {company['name']} {why_order}.{climb}" if i == 0
                  else f"{c.title} — backup contact ({group or 'other role'}).")
        cid = db.insert("contacts", {
            "company_id": company["id"], "name": c.name, "first_name": c.first_name, "title": c.title,
            "email": c.email, "email_status": c.email_status, "profile_url": c.profile_url, "source": c.source,
            "confidence": c.confidence, "rationale": reason, "rank_score": score, "is_primary": 1 if is_primary else 0,
            "created_at": db.now_iso()})
        if is_primary:
            primary_id = cid
    top, score, _ = ranked[0]
    if manual_primary:
        primary_id = manual_primary["id"]
    verified = top.email_status.endswith("verified")
    if top.source != "Team":
        ctx.log("decision", f"Chose {top.name} ({top.title}) — {why_order}.{climb} Email {top.email_status.replace('demo-', 'demo · ')}"
                        + ("" if verified else " (not verified: review before sending)"),
            {"order": order, "steps": steps, "candidates": [{"name": c.name, "title": c.title, "score": s} for c, s, _ in ranked[:5]]})
    ctx.transition("drafting", "decision-maker identified", next_action="Draft personalised email")
    return orch.AgentResult(summary=f"{top.name}, {top.title}", output={"contact_id": primary_id},
                            next=[("personalize", {})])


def add_manual(company_id: int, name: str, title: str, email: str, profile_url: str | None = None) -> int:
    company = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    if not company:
        raise LookupError("Company not found")
    name, email = (name or "").strip(), (email or "").strip().lower()
    if not name:
        raise ValueError("Name is required")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", email):
        raise ValueError("A valid email address is required")
    db.execute("UPDATE contacts SET is_primary = 0 WHERE company_id = ?", (company_id,))
    cid = db.insert("contacts", {
        "company_id": company_id, "name": name, "first_name": name.split()[0], "title": (title or "").strip(),
        "email": email, "email_status": "unverified", "profile_url": profile_url or None, "source": "manual",
        "confidence": 0.5, "rationale": "Added manually by the Growth Lead.", "rank_score": 1, "is_primary": 1,
        "created_at": db.now_iso()})
    db.log_event("contacts", "decision", f"Growth Lead added contact {name} ({title or 'no title'}); email unverified",
                 company_id=company_id)
    if company["status"] in ("contact_missing", "finding_contact", "failed", "cancelled"):
        orch.transition(company_id, "drafting", "contact added manually", agent="contacts",
                        next_action="Draft personalised email")
        run_id = orch.create_run("pipeline", "manual-contact", {"company_id": company_id})
        orch.enqueue("personalize", company_id=company_id, run_id=run_id)
    return cid


def set_primary(contact_id: int) -> None:
    c = db.one("SELECT * FROM contacts WHERE id = ?", (contact_id,))
    if not c:
        raise LookupError("Contact not found")
    db.execute("UPDATE contacts SET is_primary = 0 WHERE company_id = ?", (c["company_id"],))
    db.update("contacts", contact_id, {"is_primary": 1})
    db.log_event("contacts", "decision", f"Primary contact set to {c['name']}", company_id=c["company_id"])
