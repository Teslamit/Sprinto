"""Who to email: every person Hunter returns is scored out of 100 before anybody is chosen.

Six rules, all worked out by code from the job title, the company's size and where Hunter saw the person. Nothing here
asks an AI. The person chosen is the first one on the ladder (closest to compliance) who also reaches the pass mark.
Somebody below the pass mark, or outside the ladder, is never chosen by the agent: at most they are kept as a backup.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone

from app import db

DEFAULT = {
    "threshold": 60,   # points needed to be chosen
    "backup_from": 50,  # from here a person is kept as a backup, for the Growth Lead to pick
    "criteria": [
        {"id": "owns", "label": "Owns security or compliance", "weight": 35, "description": "Security and compliance leaders first, then IT, engineering, the CTO and the founder."},
        {"id": "decides", "label": "Can approve the budget", "weight": 25, "description": "Chiefs and founders most, then VPs, heads and directors, managers."},
        {"id": "senior", "label": "Seniority", "weight": 15, "description": "How senior the job title is."},
        {"id": "size", "label": "Right role for the company's size", "weight": 10, "description": "Founders at small companies, security owners at larger ones."},
        {"id": "current", "label": "Still works there", "weight": 10, "description": "Seen on the company's own website in the last six months counts in full."},
        {"id": "source", "label": "Name and title confirmed", "weight": 5, "description": "The company's own website counts more than any other page."},
    ],
}
IDS = [c["id"] for c in DEFAULT["criteria"]]

# A role only counts when the person leads it: "Security Engineer" or "Compliance Analyst" is not who we email.
LEADER = r"\b(ciso|cco|cio|chief|head|director|manager|lead|vp|vice president|svp|evp|president|principal|founder|co-?founder|owner)\b"
JUNIOR = r"\b(intern|junior|associate|assistant|coordinator|analyst|specialist|trainee)\b"
SELLS = r"\b(sales|marketing|partnerships?|recruit\w*|talent|customer success|account)\b"  # "Head of Security Sales" sells it, and does not own it
LEFT = re.compile(r"\b(former(ly)?|ex-|previously|retired|alum\w*)", re.I)
_TOP = r"(?:head|vp|vice president|svp|evp|director)"
# group, pattern the title must match, Hunter keywords for this step's search, label shown to the user
TIERS = [
    ("compliance", r"compliance|\bgrc\b|governance", "compliance,GRC", "compliance owner"),
    ("security", r"\bciso\b|security|infosec", "security,CISO", "security owner"),
    ("it", rf"\bcio\b|chief information officer|\b{_TOP}(?:,| of)? (?:it|information technology|infrastructure|platform|devops)\b|\b(?:it|infrastructure|platform|devops) (?:head|director|lead)\b",
     "Head of IT,IT Director,Director of IT,CIO,Head of Infrastructure,Director of Infrastructure", "IT leader"),
    # leading engineering as a whole: a "Director of Hardware Engineering" runs one team and does not own compliance
    ("eng", rf"\b{_TOP}(?:,| of)? engineering\b|\bengineering (?:head|director)\b", "engineering", "engineering leader"),
    ("cto", r"\bcto\b|chief (technology|technical|product and technology)|technology officer", "CTO,Chief Technology Officer,Chief Technical Officer", "CTO"),
    ("ceo", r"\bceo\b|chief executive|founder", "CEO,Chief Executive Officer,Founder,Co-founder", "CEO or founder"),
]
LADDER = [t[0] for t in TIERS]
TIER = {t[0]: t for t in TIERS}
STEPS = ["Compliance owner", "Security owner", "IT leader", "CTO or engineering leader", "CEO or founder"]  # as Settings shows them
SMALL_FIRST = ["ceo", "cto", "eng", "security", "it", "compliance"]
NEAR = r"\b(it|devops|infrastructure|platform|sre|site reliability|cloud|engineering|technology|security|compliance|risk)\b"

OWNS = {"compliance": (1, "Owns compliance"), "security": (1, "Owns security"), "it": (.86, "Runs IT and access to tools"), "eng": (.8, "Leads engineering, where compliance often sits"),
        "cto": (.8, "Leads technology, where compliance often sits"), "ceo": (.71, "Founder or CEO, who decides when nobody owns it"), "near": (.43, "Works close to it, but does not own it"), None: (0, "Has nothing to do with security or compliance")}
LEVEL = {"chief": (1, 1, "Chief or founder"), "vp": (.72, .8, "Vice president"), "head": (.48, .6, "Head or director"), "manager": (.24, .33, "Manager"), "none": (0, .07, "Not a leader")}
SIZE = {"small": {"ceo": 1, "cto": 1, "eng": 1, "security": .5, "it": .5, "compliance": .5, "near": .5},
        "mid": {"compliance": 1, "security": 1, "it": 1, "eng": 1, "cto": 1, "ceo": .5, "near": .5},
        "large": {"compliance": 1, "security": 1, "it": 1, "eng": .5, "cto": .5, "near": .5, "ceo": 0}}


def get() -> dict:
    return db.get_setting("contact_rubric", DEFAULT)


def validate(r: dict) -> dict:
    """Weights and marks can change; the six rules themselves cannot, because each one is worked out by code."""
    given = {c.get("id"): c for c in (r or {}).get("criteria") or [] if isinstance(c, dict)}
    if set(given) != set(IDS):
        raise ValueError("The contact rubric needs its six rules")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if not all(num(given[i].get("weight")) and 0 <= given[i]["weight"] <= 100 for i in IDS) or sum(given[i]["weight"] for i in IDS) <= 0:
        raise ValueError("At least one contact rule must count towards the score")
    mark, backup = r.get("threshold"), r.get("backup_from", DEFAULT["backup_from"])
    if not num(mark) or not 0 <= mark <= 100 or not num(backup) or not 0 <= backup <= 100:
        raise ValueError("The marks must be between 0 and 100")
    return {"threshold": mark, "backup_from": min(backup, mark), "criteria": [{**c, "weight": given[c["id"]]["weight"]} for c in DEFAULT["criteria"]]}


def role_group(title: str) -> str | None:
    """The step of the ladder this title stands on, or None when it is not a leader of any of them."""
    low = (title or "").lower()
    if not low or re.search(JUNIOR, low):
        return None
    for group, pattern, _, _ in TIERS:
        if re.search(pattern, low) and (group in ("cto", "ceo") or (re.search(LEADER, low) and not re.search(SELLS, low))):
            return group
    return None


def level(title: str) -> str:
    low = (title or "").lower()
    if re.search(JUNIOR, low):
        return "none"
    if re.search(r"\b(c[a-z]{1,2}o|ciso|chief(?! of staff)|(co-?)?founder)\b", low) or re.search(r"(?<!vice )\bpresident\b", low):
        return "chief"
    if re.search(r"\b(vp|svp|evp|vice president)\b", low):
        return "vp"
    if re.search(r"\b(head|director|lead|officer|principal)\b", low):
        return "head"
    return "manager" if re.search(r"\bmanager\b", low) else "none"


def size_band(employees: int | None) -> str | None:
    return None if not employees else "small" if employees < 50 else "mid" if employees <= 500 else "large"


def order_for(employees: int | None) -> list[str]:
    return SMALL_FIRST if size_band(employees) == "small" else LADDER


def _days(day: str | None) -> int | None:
    try:
        return (datetime.now(timezone.utc).date() - date.fromisoformat((day or "")[:10])).days
    except ValueError:
        return None


def score(title: str, employees: int | None = None, *, on_site: bool = False, seen_on: str | None = None, sources: int = 0, rubric: dict | None = None) -> dict:
    """Points for one person: the total, each rule with its reason, and whether the agent may choose them."""
    r = rubric or get()
    group, lvl, band = role_group(title), level(title), size_band(employees)
    near = group or ("near" if re.search(NEAR, (title or "").lower()) and not re.search(SELLS, (title or "").lower()) else None)
    left, days = bool(LEFT.search(title or "")), _days(seen_on)
    own = OWNS[near] if not (group == "ceo" and band == "large") else (.43, "Rarely owns compliance at a company this large")
    fit = SIZE[band].get(near, 0) if band else .5
    got = {
        "owns": own,
        "decides": (LEVEL[lvl][0], LEVEL[lvl][2]),
        "senior": (LEVEL[lvl][1], LEVEL[lvl][2]),
        "size": (fit, "Company size is not known" if not band else {1: "Right role for this size", .5: "Partly right for this size", 0: "Wrong role for this size"}[fit]),
        "current": (0, "The title says they have left") if left else (1, "On the company's website now") if on_site and (days is None or days <= 180) else (.6, "Seen in the last 12 months") if days is not None and days <= 365 else (.2, "No recent page shows it"),
        "source": (1, "On the company's own website") if on_site else (.6, "On another website") if sources else (0, "No page to check it against"),
    }
    whole = sum(c["weight"] for c in r["criteria"])
    rows = [{"id": c["id"], "label": c["label"], "max": round(100 * c["weight"] / whole, 1), "points": round(100 * c["weight"] * got[c["id"]][0] / whole, 1), "part": got[c["id"]][0], "why": got[c["id"]][1]} for c in r["criteria"]]
    total = round(sum(100 * c["weight"] * got[c["id"]][0] for c in r["criteria"]) / whole)
    on_ladder = bool(group) and lvl in ("chief", "vp", "head") and not left
    verdict = "chosen" if on_ladder and total >= r["threshold"] else "backup" if not left and near and total >= r["backup_from"] else "no"
    why = ("They have left the company" if left else f"{total} points, and {r['threshold']} are needed" if total < r["threshold"]
           else "Their role is not one that decides this" if not on_ladder else f"{total} points, over the pass mark of {r['threshold']}")
    return {"total": total, "threshold": r["threshold"], "group": group, "leads": on_ladder, "verdict": verdict, "why": why, "rows": rows}


def of_saved(contact: dict, employees: int | None) -> dict | None:
    """The points of somebody already in the list. People found before the rubric existed are scored on what is known."""
    if contact["source"] in ("manual", "Team") or not contact["title"]:
        return None
    return db.loads(contact.get("score_json"), None) or score(contact["title"], employees)


def again(saved: dict, rubric: dict) -> int:
    """The same person under other weights."""
    part = {x["id"]: x["part"] for x in saved["rows"]}
    return round(100 * sum(c["weight"] * part[c["id"]] for c in rubric["criteria"]) / sum(c["weight"] for c in rubric["criteria"]))


def preview(rubric: dict) -> dict:
    """How many of the people already found would reach the pass mark."""
    rows = db.q("SELECT ct.title, ct.source, ct.score_json, c.employees FROM contacts ct JOIN companies c ON c.id = ct.company_id")
    known = [s for s in (of_saved(r, r["employees"]) for r in rows) if s]
    return {"found": len(known), "passing": sum(s["leads"] and again(s, rubric) >= rubric["threshold"] for s in known)}


def of(contact, employees: int | None, rubric: dict | None = None) -> dict:
    return score(contact.title, employees, on_site=contact.on_site, seen_on=contact.seen_on, sources=contact.sources, rubric=rubric)


def right_domain(email: str | None, domain: str) -> bool:
    """An address at another company is never used, even when Hunter returns it."""
    host = (email or "").lower().rpartition("@")[2]
    return host == domain.lower() or host.endswith("." + domain.lower())


def rank(people: list, order: list[str], employees: int | None, rubric: dict | None = None) -> list[tuple]:
    """(person, score) with the one to email first: ladder step, then points. A verified address breaks a tie.
    Whoever leads engineering and the CTO share one step, so the points decide between them."""
    r = rubric or get()
    scored = [(c, of(c, employees, r)) for c in people]
    step = lambda g: min(order.index("eng"), order.index("cto")) if g in ("eng", "cto") else order.index(g)
    kind = {"chosen": 0, "backup": 1, "no": 2}
    return sorted(scored, key=lambda x: (kind[x[1]["verdict"]], step(x[1]["group"]) if x[1]["verdict"] == "chosen" else 0, -x[1]["total"],
                                         0 if x[0].email_status.endswith("verified") and not x[0].email_status.endswith("unverified") else 1))
