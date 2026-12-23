"""Personalization Agent: writes the outreach email from stored evidence.

The draft is built as structured parts (greeting, sentences tagged with the
evidence they rely on, CTA, sign-off). Groq writes the parts when
configured; otherwise a composer builds them from the strongest verbatim
facts. In both cases learned preferences are then applied deterministically,
and a grounding check rejects any number that does not appear in evidence.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from app import db
from app import orchestrator as orch
from app.agents import learning
from app.agents.learning import DraftStruct, Sentence
from app.agents.research import frameworks_in, in_progress_frameworks
from app.llm import LLMError, get_llm, obj

ROLE = re.compile(r"((?:Head of [A-Z][\w&/]*(?: (?:&|and) [A-Z][\w&/]*)?)|(?:Chief )?[A-Z][\w&/]*(?: [A-Z&][\w&/]*){0,4} "
                  r"(?:Analyst|Engineer|Manager|Lead|Officer|Director))(?: \(([^)]*)\))?")
PRIORITY = ["audit_prep", "hiring", "security_review", "compliance", "expansion", "enterprise", "funding"]
INSTRUCTIONS = {"shorter": "Make it shorter", "stronger": "Stronger personalization",
                "warmer": "Warmer, more casual tone", "formal": "More formal tone"}


def page_label(url: str | None) -> str:
    path = urlparse(url or "").path.strip("/").lower()
    for key, label in (("security", "security page"), ("trust", "trust center"), ("careers", "careers page"),
                       ("jobs", "careers page"), ("pricing", "pricing page"), ("about", "about page"),
                       ("customers", "customers page")):
        if key in path:
            return label
    return "website"


def join_words(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


DEFAULT_FACTS = [
    "Sprinto automates evidence collection and continuous control monitoring for {frameworks}, so audits run on autopilot instead of spreadsheets.",
    "Sprinto supports SOC 2, ISO 27001, HIPAA and GDPR.",
    "Sprinto connects to the cloud and business tools a company already uses to collect evidence.",
]


def product_facts() -> list[str]:
    """The only things the agent may say about Sprinto. Edited in Settings; the first one introduces Sprinto."""
    return db.get_setting("product_facts") or DEFAULT_FACTS


def save_product_facts(facts: list[str]) -> list[str]:
    clean = [re.sub(r"\s+", " ", f).strip()[:300] for f in facts if f and f.strip()][:20]
    if not clean:
        raise ValueError("Keep at least one product fact: the first one introduces Sprinto in every email")
    db.set_setting("product_facts", clean)
    db.log_event("approval", "decision", f"Growth Lead updated the approved product facts ({len(clean)})")
    return clean


def with_company(subject: str) -> str:
    """Every first email names the company in its subject."""
    return subject if "{company}" in subject else f"{{company}}: {subject}"


def name_waiting() -> int:
    """All emails arrive in one inbox, so each waiting first email says in its subject which company it is about.
    Only the agent's own subjects are touched: one the Growth Lead wrote is their choice."""
    rows = [r for r in db.q("SELECT d.id, d.subject, d.original_subject, d.body, c.name FROM drafts d JOIN companies c ON c.id = d.company_id "
                            "WHERE d.kind = 'initial' AND d.status = 'draft'")
            if r["name"].lower() not in r["subject"].lower() and r["subject"].strip() == (r["original_subject"] or "").strip()]
    for r in rows:
        subject, now = f"{r['name']}: {r['subject']}"[:200], db.now_iso()
        db.update("drafts", r["id"], {"subject": subject, "original_subject": subject, "updated_at": now})
        version = (db.scalar("SELECT MAX(version) FROM draft_versions WHERE draft_id = ?", (r["id"],)) or 0) + 1
        db.insert("draft_versions", {"draft_id": r["id"], "version": version, "subject": subject, "body": r["body"], "author": "agent",
                                     "note": "Company name added to the subject", "created_at": now})
    return len(rows)


def describe(fact: dict, company: str) -> tuple[str, str] | None:
    """Return (observation clause, subject) for a fact, using only what the snippet says."""
    s, cat = fact["snippet"] or "", fact["category"]
    fw = frameworks_in(s)
    if cat == "audit_prep" and fw:
        in_progress = in_progress_frameworks(s) or fw
        if "coming soon" in s.lower():
            return f"your {in_progress[0]} report is listed as coming soon", f"{in_progress[0]} at {company}"
        return f"{join_words(in_progress)} {'is' if len(in_progress) == 1 else 'are'} in progress", f"{in_progress[0]} at {company}"
    if cat == "hiring":
        roles = [m for m in ROLE.findall(s) if re.search(r"(?i)grc|compliance|security|privacy", m[0])]
        if roles:
            role, note = roles[0]
            extra = f" ({note})" if note and len(note) < 40 else ""
            return f"you're hiring a {role}{extra}", f"Your {role} search at {company}"
        return "you're hiring for security and compliance", f"Security hiring at {company}"
    if cat == "security_review":
        low = s.lower()
        if "questionnaire" in low:
            return "security questionnaires are a regular part of your enterprise deals", f"Security reviews at {company}"
        if "sso" in low or "audit" in low or "residency" in low:
            return "your Enterprise plan already promises SSO, audit logs and similar controls", f"Enterprise readiness at {company}"
        return None
    if cat == "compliance" and fw:
        return f"you mention {join_words(fw)}", f"{fw[0]} at {company}"
    if cat == "expansion":
        loc = re.search(r"\b(Europe|London|Berlin|North America|the US|US|UK|EMEA|APAC|India)\b", s)
        if loc:
            return f"you're expanding into {loc.group(1)}", f"{company} in {loc.group(1)}"
        if "enterprise" in s.lower():
            return "you're launching an enterprise offering", f"{company} Enterprise"
        return None
    if cat == "enterprise":
        if re.search(r"(?i)fortune \d+", s):
            return "you work with " + re.search(r"(?i)fortune \d+", s).group(0).title() + " companies", f"Enterprise deals at {company}"
        return "you're selling to enterprise customers", f"Enterprise deals at {company}"
    if cat == "funding":
        m = re.search(r"(?i)series [a-h]", s)
        if m:
            return f"you recently raised a {m.group(0).title()}", f"{company} after the {m.group(0).title()}"
    return None


BRIDGES = {
    "audit_prep": "Getting through the first audit is usually the easy part; keeping evidence current across every framework is where teams lose weeks.",
    "hiring": "A first compliance hire often spends the first months chasing screenshots and policy sign-offs instead of improving security.",
    "security_review": "Each new enterprise deal tends to bring another questionnaire and another round of evidence gathering.",
    "compliance": "Keeping those frameworks continuously audit-ready usually means a lot of manual evidence collection.",
    "expansion": "New markets bring new requirements, and ISO 27001 and GDPR questions show up quickly in European deals.",
    "enterprise": "Enterprise buyers usually ask for SOC 2 before they sign, which can stall deals late in the cycle.",
    "funding": "After a raise, the enterprise pipeline usually grows faster than the compliance programme behind it.",
}


def pick_facts(evidence: list[dict]) -> list[tuple[dict, str, str]]:
    facts = [e for e in evidence if e["kind"] == "fact"]
    chosen, used_cats = [], set()
    for cat in PRIORITY:
        for f in sorted((x for x in facts if x["category"] == cat), key=lambda x: -x["confidence"]):
            d = describe(f, "{company}")
            if d and cat not in used_cats:
                chosen.append((f, d[0], d[1]))
                used_cats.add(cat)
                break
    return chosen


def compose(evidence: list[dict], instruction: str | None) -> tuple[DraftStruct, str, list[int], float]:
    picks = pick_facts(evidence)
    if not picks:
        # Never invent a personal hook: leave a placeholder the Growth Lead must fill before approval.
        d = DraftStruct(subject="Compliance at {company}", greeting="Hi {first},", paragraphs=[
            [Sentence("[Add a specific opening: the agent found no strong public signal for {company}]", "opening")],
            [Sentence(product_facts()[0].replace("{frameworks}", "SOC 2 and ISO 27001"), "pitch")]],
            cta="Would a 30-minute walkthrough next week be useful?", sign_off="Best,\n{sender}")
        return d, ("No strong public signal was found, so the opening is left for you to write. "
                   "Approval is blocked until the placeholder is replaced."), [], 0.3
    (f1, clause1, subject), rest = picks[0], picks[1:]
    fws = frameworks_in(" ".join(e["snippet"] or "" for e in evidence if e["kind"] == "fact"))
    target = [f for f in fws if "TYPE I" != f.upper()[-6:]] or ["SOC 2", "ISO 27001"]
    pitch_fw = join_words(sorted(set(re.sub(r" Type I+$", "", f) for f in target + ["SOC 2"]), key=len)[:4])

    opening = Sentence(f"I was reading {{company}}'s {page_label(f1['source_url'])} and noticed {clause1}.", "opening",
                       False, [f1["id"]])
    para1 = [opening]
    used = [f1["id"]]
    # Skip supporting facts that only repeat the opening (e.g. "SOC 2 is in progress" + "you mention SOC 2").
    opening_fw = set(frameworks_in(clause1))
    rest = [r for r in rest if not (r[0]["category"] in ("compliance", "audit_prep")
                                    and set(frameworks_in(r[1])) <= opening_fw)]
    if rest and instruction != "shorter":
        f2, clause2, _ = rest[0]
        para1.append(Sentence(f"I also saw {clause2}.", "extra", True, [f2["id"]]))
        used.append(f2["id"])
    if instruction == "stronger" and len(rest) > 1:
        f3, clause3, _ = rest[1]
        para1.append(Sentence(f"And {clause3}.", "extra", True, [f3["id"]]))
        used.append(f3["id"])
    para2 = []
    if instruction != "shorter":
        para2.append(Sentence(BRIDGES[f1["category"]], "bridge", True))
    para2.append(Sentence(product_facts()[0].replace("{frameworks}", pitch_fw), "pitch"))
    d = DraftStruct(subject=subject, greeting="Hi {first},", paragraphs=[para1, para2],
                    cta="Would a 30-minute walkthrough next week be useful?", sign_off="Best,\n{sender}")
    reasons = [f"Opens with “{clause1}” (from the {page_label(f1['source_url'])})"]
    if len(used) > 1:
        reasons.append(f"adds {len(used) - 1} supporting signal(s)")
    reasons.append(f"ties it to {f1['category'].replace('_', ' ')} pain before introducing Sprinto")
    confidence = round(min(0.95, 0.55 + 0.1 * len(used) + 0.2 * f1["confidence"] - 0.1), 2)
    return d, "; ".join(reasons) + ".", used, confidence


DRAFT_SCHEMA = obj({
    "subject": {"type": "string"},
    "greeting": {"type": "string"},
    "paragraphs": {"type": "array", "items": {"type": "array", "items": obj({
        "text": {"type": "string"},
        "role": {"type": "string", "enum": ["opening", "bridge", "pitch", "extra", "body"]},
        "evidence_ids": {"type": "array", "items": {"type": "integer"}},
    })}},
    "cta": {"type": "string"},
    "rationale": {"type": "string"},
    "confidence": {"type": "number"},
})

SYSTEM = ("You write first-touch outbound emails for Sprinto, which automates SOC 2, ISO 27001, HIPAA and GDPR "
          "compliance for SaaS companies. Write like a thoughtful peer, not a salesperson: a specific opening that "
          "proves you read the company's site, one sentence linking that signal to a compliance/security challenge, "
          "a one-sentence introduction of Sprinto, and a low-friction question as the call to action. 70–120 words. "
          "Use only facts from the evidence list and cite their ids on each sentence. No invented numbers, customer "
          "names, metrics, or claims about Sprinto beyond the approved product facts. No links, prices, discounts, "
          "guarantees or percentages. The subject names the company. Use {first} for the recipient's first name "
          "and {company} for the company name.")


def _llm_compose(ctx, company, contact, evidence, prefs, instruction, qualification):
    llm = get_llm()
    if not llm.available:
        return None
    ev = "\n".join(f"[{e['id']}] {e['kind']}/{e['category']}: {e['claim']}" + (f" — \"{e['snippet']}\"" if e["snippet"] else "")
                   + (f" ({page_label(e['source_url'])})" if e["source_url"] else "") for e in evidence)
    pref_text = "\n".join(f"- {learning.KIND_LABELS.get(p['kind'], p['kind'])}: {p['value']}" for p in prefs) or "(none yet)"
    past = learning.similar_corrections("initial", ev)
    prompt = (f"Recipient: {contact['name']}, {contact['title']} at {company['name']}.\n"
              f"Why they qualified: {qualification or 'n/a'}\n\nEvidence:\n{ev}\n\n"
              f"The Growth Lead's learned writing preferences (follow them):\n{pref_text}\n\n"
              + "Approved product facts (say nothing about Sprinto beyond these):\n" + "\n".join(f"- {x.replace('{frameworks}', 'SOC 2 and ISO 27001')}" for x in product_facts()) + "\n\n"
              + (("How the Growth Lead corrected similar emails before (do not repeat what they changed):\n" + learning.corrections_text(past) + "\n\n") if past else "")
              + (f"Special instruction for this version: {INSTRUCTIONS[instruction]}.\n" if instruction in INSTRUCTIONS else "")
              + "Return the email as structured parts.")
    try:
        data = ctx.tool(f"Groq ({llm.name}): draft email", lambda: llm.json(
            system=SYSTEM, prompt=prompt, schema=DRAFT_SCHEMA, effort="medium", max_tokens=3000),
            lambda r: f"subject “{r.get('subject', '')[:60]}”")
    except LLMError as exc:
        ctx.log("warning", f"LLM drafting unavailable ({exc}); using rules composer")
        return None
    valid = {e["id"] for e in evidence}
    paragraphs, used = [], []
    for para in data.get("paragraphs", []):
        out = []
        for s in para:
            ids = [i for i in s.get("evidence_ids", []) if i in valid]
            used += ids
            out.append(Sentence(s.get("text", "").strip(), s.get("role", "body"), s.get("role") in ("extra", "bridge"), ids))
        if out:
            paragraphs.append(out)
    opening = next((s for p in paragraphs for s in p if s.role == "opening"), None)
    if not opening or not opening.evidence_ids:
        ctx.log("warning", "Model draft's opening did not cite evidence; using rules composer")
        return None
    evidence_text = " ".join((e["snippet"] or "") + " " + e["claim"] for e in evidence)
    evidence_text += " " + " ".join(product_facts())
    body_text = " ".join(s.text for p in paragraphs for s in p) + " " + data.get("subject", "")
    stray = [n for n in re.findall(r"\d[\d,.]*%?", body_text) if n.rstrip(".,") not in evidence_text and n not in ("20", "30", "15")]
    if stray:
        ctx.log("warning", f"Model draft contained numbers not found in evidence ({', '.join(stray[:3])}); using rules composer")
        return None
    d = DraftStruct(subject=data.get("subject", "").strip()[:120], greeting=data.get("greeting", "Hi {first},").strip(),
                    paragraphs=paragraphs, cta=data.get("cta", "").strip(), sign_off="Best,\n{sender}")
    conf = max(0.0, min(1.0, float(data.get("confidence", 0.7))))
    return d, data.get("rationale", "")[:400], sorted(set(used)), conf


def apply_instruction(d: DraftStruct, instruction: str | None) -> list[str]:
    if instruction == "warmer":
        d.greeting, d.cta = "Hey {first},", "Open to a quick chat next week?"
        d.sign_off = "Cheers,\n{sender}"
        return ["Warmer tone (greeting, CTA, sign-off)"]
    if instruction == "formal":
        d.greeting, d.cta = "Hello {first},", "Would you be open to a brief call next week?"
        d.sign_off = "Kind regards,\n{sender}"
        return ["More formal tone (greeting, CTA, sign-off)"]
    if instruction == "shorter":
        learning.enforce_length(d, 70)
        return ["Shortened to the essentials"]
    if instruction == "stronger":
        return ["Added more company-specific signals"]
    return []


def generate(company: dict, contact: dict, instruction: str | None, ctx=None) -> dict:
    evidence = db.q("SELECT * FROM evidence WHERE company_id = ? ORDER BY confidence DESC, id", (company["id"],))
    prefs = learning.active_preferences()
    qual = db.one("SELECT rationale FROM qualifications WHERE company_id = ? ORDER BY id DESC LIMIT 1", (company["id"],))
    result = _llm_compose(ctx, company, contact, evidence, prefs, instruction, qual and qual["rationale"]) if ctx else None
    engine = get_llm().name if result else "rules"
    if not result:
        result = compose(evidence, instruction)
    d, rationale, used, confidence = result
    d, applied = learning.apply_preferences(d, prefs)
    applied += apply_instruction(d, instruction)
    sender = db.get_setting("sender_name", "Alex from Sprinto")
    d.subject = with_company(d.subject.replace(company["name"], "{company}"))
    subject, body = d.render(contact.get("first_name") or contact["name"].split()[0], company["name"], sender)
    return {"subject": subject, "body": body, "rationale": rationale, "evidence_ids": used, "confidence": confidence,
            "engine": engine, "applied": applied}


@orch.register("personalize")
def run(ctx: orch.AgentContext) -> orch.AgentResult:
    company = ctx.company()
    contact = db.one("SELECT * FROM contacts WHERE company_id = ? AND is_primary = 1", (company["id"],))
    if not contact:
        ctx.transition("contact_missing", "no primary contact", next_action="Add a contact manually")
        return orch.AgentResult(summary="No primary contact")
    if company["status"] != "drafting":
        ctx.transition("drafting", "drafting started")
    instruction = ctx.input.get("instruction")
    draft_id = ctx.input.get("draft_id")
    out = generate(company, contact, instruction, ctx)
    now = db.now_iso()
    if draft_id:
        draft = db.one("SELECT * FROM drafts WHERE id = ?", (draft_id,))
        if not draft or draft["status"] not in ("draft", "rejected"):
            raise orch.AgentFailure("Draft can no longer be regenerated", retryable=False)
        version = (db.scalar("SELECT MAX(version) FROM draft_versions WHERE draft_id = ?", (draft_id,)) or 0) + 1
        db.update("drafts", draft_id, {
            "subject": out["subject"], "body": out["body"], "original_subject": out["subject"],
            "original_body": out["body"], "rationale": out["rationale"], "evidence_ids_json": db.dumps(out["evidence_ids"]),
            "confidence": out["confidence"], "engine": out["engine"], "preferences_applied_json": db.dumps(out["applied"]),
            "status": "draft", "rejected_reason": None, "contact_id": contact["id"], "updated_at": now})
    else:
        db.execute("UPDATE drafts SET status = 'superseded', updated_at = ? WHERE company_id = ? AND kind = 'initial' "
                   "AND status IN ('draft','rejected')", (now, company["id"]))
        draft_id = db.insert("drafts", {
            "company_id": company["id"], "contact_id": contact["id"], "kind": "initial", "status": "draft",
            "subject": out["subject"], "body": out["body"], "original_subject": out["subject"],
            "original_body": out["body"], "rationale": out["rationale"], "evidence_ids_json": db.dumps(out["evidence_ids"]),
            "confidence": out["confidence"], "engine": out["engine"], "preferences_applied_json": db.dumps(out["applied"]),
            "created_at": now, "updated_at": now})
        version = 1
    db.insert("draft_versions", {"draft_id": draft_id, "version": version, "subject": out["subject"], "body": out["body"],
                                 "author": "agent", "note": INSTRUCTIONS.get(instruction or "", "Generated"),
                                 "created_at": now})
    ctx.log("decision", f"Draft v{version} ready for approval: “{out['subject']}” ({len(out['evidence_ids'])} evidence "
                        f"item(s), {len(out['applied'])} preference(s) applied, engine: {out['engine']})",
            {"draft_id": draft_id, "applied": out["applied"], "instruction": instruction})
    ctx.transition("awaiting_approval", "draft ready", next_action="Review and approve email")
    return orch.AgentResult(summary=f"Draft #{draft_id} v{version}", output={"draft_id": draft_id})
