"""Rubric tests: made-up companies and people with the answer a careful person would give, run through the exact code
that scores real ones. Free, instant, nothing is saved or looked up, and no Hunter credit is used."""
from __future__ import annotations

from app.agents import contact_rubric, contacts, qualification
from app.integrations.contacts import RawContact

SAAS = {"is_saas": 1, "is_b2b": 1}
# (what the company is, its profile, facts found on its website, the right answers)
FIT_CASES = [
    ("B2B software, Series B, preparing for SOC 2, sells to enterprises", {**SAAS, "funding_stage": "Series B"}, ["audit_prep", "compliance", "enterprise"], ("qualified",)),
    ("Contract software for legal teams, Series A, asked for security reviews", {**SAAS, "funding_stage": "Series A"}, ["security_review", "compliance", "enterprise"], ("qualified",)),
    ("Software for car dealers, Series A, opening in the US", {**SAAS, "funding_stage": "Series A"}, ["enterprise", "expansion"], ("qualified", "needs_review")),
    ("Hiring its first compliance lead after a Series A", {**SAAS, "funding_stage": "Series A"}, ["hiring", "compliance", "enterprise"], ("qualified",)),
    ("Data software that already has its own compliance team", {**SAAS, "funding_stage": "Series B"}, ["compliance", "mature_compliance"], ("needs_review", "disqualified")),
    ("Large late-stage software company with a finished programme", {**SAAS, "funding_stage": "Series E"}, ["enterprise", "compliance", "mature_compliance"], ("needs_review", "disqualified")),
    ("Seed-stage tool with nothing about security", {**SAAS, "funding_stage": "Seed"}, ["product"], ("needs_review", "disqualified")),
    ("Food delivery app for consumers", {"is_saas": 0, "is_b2b": 0, "funding_stage": "Series C"}, ["consumer"], ("disqualified",)),
    ("Design and IT services agency", {"is_saas": 0, "is_b2b": 1}, ["services", "enterprise"], ("disqualified",)),
    ("Website that does not say what it sells", {}, [], ("needs_review",)),
]
# (the situation, people in the company or None when unknown, who Hunter returned, the title that should be chosen or None).
# A person is (title, email status) and, when it matters, an address at another company.
CONTACT_CASES = [
    ("The compliance owner comes before the CEO", 200, [("CEO", "verified"), ("Head of Compliance", "verified")], "Head of Compliance"),
    ("The IT leader when nobody owns security", 300, [("CEO", "verified"), ("Director of Infrastructure", "verified")], "Director of Infrastructure"),
    ("Engineering leads when nobody is closer", 120, [("Software Engineer", "verified"), ("VP of Engineering", "verified")], "VP of Engineering"),
    ("The founder at a company of 20", 20, [("Head of Security", "verified"), ("Founder & CEO", "verified")], "Founder & CEO"),
    ("The CTO and the head of engineering: points decide", 90, [("Head of Engineering", "unknown"), ("CTO", "verified")], "CTO"),
    ("A junior is passed over for the CTO", 90, [("Compliance Analyst", "verified"), ("CTO", "verified")], "CTO"),
    ("One hardware team's director is not the owner", None, [("Director of Hardware Engineering", "unknown")], None),
    ("Marketing and finance chiefs are not the owner", 150, [("Chief Marketing Officer", "verified"), ("CFO", "verified")], None),
    ("A manager alone is left for you to decide", 400, [("Compliance Manager", "verified")], None),
    ("Somebody who left is never chosen", 80, [("Former CISO", "verified"), ("CTO", "verified")], "CTO"),
    ("Selling security is not owning it", 60, [("Head of Security Sales", "verified"), ("Co-founder", "verified")], "Co-founder"),
    ("An address that does not work is skipped", 200, [("CISO", "invalid"), ("Head of Engineering", "verified")], "Head of Engineering"),
    ("An address at another company is skipped", 200, [("CISO", "verified", "sam@elsewhere.example"), ("CTO", "verified")], "CTO"),
]


def fit(rubric: dict | None = None) -> dict:
    rubric, rows = rubric or qualification.get_rubric(), []
    for name, company, facts, right in FIT_CASES:
        evidence = [{"id": i + 1, "kind": "fact", "category": f, "confidence": .9} for i, f in enumerate(facts)]
        got = qualification.score(rubric, qualification.rule_verdicts(rubric, company, evidence))
        rows.append({"name": name, "got": got["decision"], "should": right[0], "points": round(got["score"]), "ok": got["decision"] in right})
    return _sum(rows)


def people(rubric: dict | None = None) -> dict:
    rubric, rows = rubric or contact_rubric.get(), []
    for name, employees, found, right in CONTACT_CASES:
        raw = [RawContact(name=f"Person {i + 1}", first_name="Person", title=p[0], email=p[2] if len(p) > 2 else f"p{i}@practice.example", email_status=p[1],
                          profile_url=None, source="Practice", confidence=.9, on_site=True, sources=1) for i, p in enumerate(found)]
        ranked = contact_rubric.rank([c for c in raw if contacts._usable(c, "practice.example")], contact_rubric.order_for(employees), employees, rubric)
        best = ranked[0] if ranked else None
        got = best[0].title if best and best[1]["verdict"] == "chosen" else None
        rows.append({"name": name, "got": got, "should": right, "points": best[1]["total"] if best else None, "ok": got == right})
    return _sum(rows)


def _sum(rows: list[dict]) -> dict:
    return {"correct": sum(r["ok"] for r in rows), "total": len(rows), "rows": rows}


def run() -> dict:
    return {"fit": fit(), "people": people()}
