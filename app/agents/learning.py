"""Learning & Memory Agent.

When the Growth Lead approves an edited draft, the difference between what the
agent wrote and what was approved is broken into observations (shortened,
greeting changed, CTA replaced, sentence removed, cliché removed...).
Observations become an *active* preference only once the same correction has
been seen at least `MIN_SUPPORT` times, so a one-off edit is never turned into
a permanent rule. Preferences are applied deterministically to every new draft
and are fully inspectable / editable / removable from the Learning screen.
"""
from __future__ import annotations

import difflib
import math
import re
import statistics
from dataclasses import dataclass, field

from app import db

MIN_SUPPORT = 2
SINGLE_VALUED = {"greeting", "sign_off", "cta", "subject_case", "max_words"}
CLICHES = ["i hope this email finds you well", "i hope this finds you well", "i wanted to reach out", "just checking in",
           "touch base", "circle back", "game-changer", "game changer", "best-in-class", "on autopilot", "seamless",
           "leverage", "quick question", "synergy", "cutting-edge", "world-class", "revolutionize", "hassle-free"]
KIND_LABELS = {"greeting": "Greeting", "sign_off": "Sign-off", "cta": "Call to action", "max_words": "Email length",
               "subject_case": "Subject style", "avoid_sentence": "Removed sentence", "avoid_phrase": "Avoided phrase",
               "note": "Style note"}


# ---------------------------------------------------------------- structured drafts

@dataclass
class Sentence:
    text: str
    role: str = "body"          # opening | bridge | pitch | extra | body
    optional: bool = False
    evidence_ids: list[int] = field(default_factory=list)


@dataclass
class DraftStruct:
    subject: str
    greeting: str
    paragraphs: list[list[Sentence]]
    cta: str
    sign_off: str

    def render(self, first: str, company: str, sender: str) -> tuple[str, str]:
        def fill(s: str) -> str:
            return s.replace("{first}", first).replace("{company}", company).replace("{sender}", sender)
        parts = [fill(self.greeting)]
        for para in self.paragraphs:
            text = " ".join(fill(s.text) for s in para if s.text.strip())
            if text:
                parts.append(text)
        if self.cta.strip():
            parts.append(fill(self.cta))
        parts.append(fill(self.sign_off))
        return fill(self.subject), "\n\n".join(p.strip() for p in parts if p.strip())


def word_count(text: str) -> int:
    return len(re.findall(r"\b[\w'’-]+\b", text))


# ---------------------------------------------------------------- parsing edited text

GREETING_RE = re.compile(r"^(hi|hey|hello|dear|good (morning|afternoon)|greetings)\b", re.I)
SIGNOFF_RE = re.compile(r"^(best|thanks|thank you|cheers|regards|kind regards|warm regards|warmly|talk soon|all the best|sincerely)\b", re.I)


def placeholders(text: str, first: str, company: str, sender: str) -> str:
    out = text
    for value, ph in ((sender, "{sender}"), (company, "{company}"), (first, "{first}")):
        if value:
            out = re.sub(re.escape(value), ph, out, flags=re.I)
    return out.strip()


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def parse_body(body: str) -> dict:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", body.strip()) if b.strip()]
    greeting, sign_off = "", ""
    if blocks and GREETING_RE.match(blocks[0]) and len(blocks[0].split("\n")[0]) <= 40:
        first_line, _, rest = blocks[0].partition("\n")
        greeting = first_line.strip()
        blocks = ([rest.strip()] if rest.strip() else []) + blocks[1:]
    if blocks:
        last = blocks[-1]
        lines = [l.strip() for l in last.split("\n") if l.strip()]
        if lines and SIGNOFF_RE.match(lines[0]) and len(lines) <= 3:
            sign_off = "\n".join(lines)
            blocks = blocks[:-1]
        elif len(lines) >= 2 and SIGNOFF_RE.match(lines[-2]):
            sign_off = "\n".join(lines[-2:])
            blocks[-1] = "\n".join(lines[:-2])
            blocks = [b for b in blocks if b.strip()]
    sentences = [s for b in blocks for s in split_sentences(b.replace("\n", " "))]
    cta = next((s for s in reversed(sentences) if s.endswith("?")), "")
    middle = [s for s in sentences if s != cta]
    return {"greeting": greeting, "sign_off": sign_off, "cta": cta, "sentences": middle, "all": sentences}


def struct_from_text(subject: str, body: str) -> DraftStruct:
    """Rebuild an editable structure from finished email text, so preferences can be applied to it for a preview.
    The first sentence is the opening (kept); the rest are optional body sentences a length limit may trim."""
    p = parse_body(body)
    blocks = [b.strip() for b in re.split(r"\n\s*\n", body.strip()) if b.strip()]
    if p["greeting"] and blocks and blocks[0].startswith(p["greeting"]):
        rest = blocks[0][len(p["greeting"]):].strip()
        blocks = ([rest] if rest else []) + blocks[1:]
    if p["sign_off"] and blocks:
        last, so = blocks[-1], p["sign_off"]
        if last.endswith(so):
            blocks = blocks[:-1] + ([last[: -len(so)].strip()] if last[: -len(so)].strip() else [])
    paragraphs: list[list[Sentence]] = []
    first = True
    for b in blocks:
        para = []
        for s in split_sentences(b.replace("\n", " ")):
            if s == p["cta"]:
                continue
            para.append(Sentence(s, role="opening" if first else "body", optional=not first))
            first = False
        if para:
            paragraphs.append(para)
    return DraftStruct(subject=subject, greeting=p["greeting"], paragraphs=paragraphs, cta=p["cta"], sign_off=p["sign_off"])


def _similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


# ---------------------------------------------------------------- observations

def observe_edit(draft: dict, first: str, company: str, sender: str) -> list[tuple[str, str, dict]]:
    """Compare the agent's draft with the approved version; return (kind, value, detail) observations."""
    orig_body, new_body = draft["original_body"], draft["body"]
    orig_subject, new_subject = draft["original_subject"], draft["subject"]
    if orig_body.strip() == new_body.strip() and orig_subject.strip() == new_subject.strip():
        return []
    ph = lambda s: placeholders(s, first, company, sender)  # noqa: E731
    o, n = parse_body(orig_body), parse_body(new_body)
    obs: list[tuple[str, str, dict]] = []

    wo, wn = word_count(orig_body), word_count(new_body)
    if wn <= 0.85 * wo:
        obs.append(("max_words", str(wn), {"before": wo, "after": wn}))
    if n["greeting"] and ph(n["greeting"]) != ph(o["greeting"]):
        obs.append(("greeting", ph(n["greeting"]), {"before": ph(o["greeting"])}))
    if n["sign_off"] and ph(n["sign_off"]) != ph(o["sign_off"]):
        obs.append(("sign_off", ph(n["sign_off"]), {"before": ph(o["sign_off"])}))
    if n["cta"] and o["cta"] and _similar(ph(n["cta"]), ph(o["cta"])) < 0.8:
        obs.append(("cta", ph(n["cta"]), {"before": ph(o["cta"])}))
    for s in o["sentences"]:
        if not any(_similar(ph(s), ph(t)) >= 0.75 for t in n["all"]):
            obs.append(("avoid_sentence", ph(s), {}))
    low_o, low_n = orig_body.lower(), new_body.lower()
    for phrase in CLICHES:
        if phrase in low_o and phrase not in low_n:
            obs.append(("avoid_phrase", phrase, {}))
    if new_subject and new_subject == new_subject.lower() and orig_subject != orig_subject.lower():
        obs.append(("subject_case", "lowercase", {}))
    return obs


def record_edit(draft_id: int) -> list[dict]:
    draft = db.one("SELECT * FROM drafts WHERE id = ?", (draft_id,))
    if not draft:
        return []
    company = db.one("SELECT * FROM companies WHERE id = ?", (draft["company_id"],)) or {}
    contact = db.one("SELECT * FROM contacts WHERE id = ?", (draft["contact_id"],)) if draft["contact_id"] else None
    sender = db.get_setting("sender_name", "Alex from Sprinto")
    obs = observe_edit(draft, (contact or {}).get("first_name") or "", company.get("name", ""), sender)
    for kind, value, detail in obs:
        db.insert("edit_observations", {"draft_id": draft_id, "kind": kind, "value": value[:400],
                                        "detail_json": db.dumps(detail), "created_at": db.now_iso()})
    if obs:
        db.log_event("learning", "learning", f"Recorded {len(obs)} edit observation(s) from approved draft #{draft_id}: "
                     + ", ".join(sorted({KIND_LABELS.get(k, k) for k, _, _ in obs})),
                     company_id=draft["company_id"], detail=[{"kind": k, "value": v} for k, v, _ in obs])
        changes = aggregate()
        for ch in changes:
            db.log_event("learning", "learning", ch, company_id=draft["company_id"])
    return [{"kind": k, "value": v} for k, v, _ in obs]


def aggregate() -> list[str]:
    """Rebuild learned preferences from observations. Returns human-readable changes."""
    rows = db.q("SELECT * FROM edit_observations ORDER BY id")
    groups: dict[str, list[dict]] = {}
    for r in rows:
        key = r["kind"] if r["kind"] in SINGLE_VALUED else f"{r['kind']}:{r['value']}"
        groups.setdefault(key, []).append(r)
    changes = []
    for key, obs in groups.items():
        kind = obs[0]["kind"]
        drafts = sorted({o["draft_id"] for o in obs})
        if kind == "max_words":
            vals = [int(o["value"]) for o in obs]
            value = str(int(math.ceil(statistics.median(vals) / 10.0) * 10))
            support = len(drafts)
            explanation = f"You shortened {support} draft(s) (to {', '.join(map(str, vals[-4:]))} words). Target ≈ {value} words."
        elif kind in SINGLE_VALUED:
            counts: dict[str, list[int]] = {}
            for o in obs:
                counts.setdefault(o["value"], []).append(o["draft_id"])
            value = max(counts, key=lambda v: (len(set(counts[v])), max(counts[v])))
            support = len(set(counts[value]))
            explanation = f"You changed the {KIND_LABELS[kind].lower()} to this in {support} approved draft(s)."
        else:
            value = obs[0]["value"]
            support = len(drafts)
            explanation = (f"You removed this sentence from {support} approved draft(s)." if kind == "avoid_sentence"
                           else f"You removed the phrase “{value}” from {support} approved draft(s).")
        # Enough matching edits make a rule *suggested*: it is only applied once the Growth Lead accepts it.
        status = "suggested" if support >= MIN_SUPPORT else "candidate"
        existing = db.one("SELECT * FROM preferences WHERE key = ?", (key,))
        evidence = {"draft_ids": drafts, "observations": len(obs)}
        if existing:
            if existing["source"] == "manual":
                continue
            new_status = existing["status"] if existing["status"] in ("disabled", "removed", "active") else status
            if existing["status"] != new_status and new_status == "suggested":
                changes.append(f"Rule suggested, waiting for your OK — {KIND_LABELS.get(kind, kind)}: {value}")
            db.update("preferences", existing["id"], {"value": value, "status": new_status, "support": support,
                                                      "explanation": explanation, "evidence_json": db.dumps(evidence),
                                                      "updated_at": db.now_iso()})
        else:
            db.insert("preferences", {"key": key, "kind": kind, "value": value, "status": status, "support": support,
                                      "source": "learned", "explanation": explanation,
                                      "evidence_json": db.dumps(evidence), "updated_at": db.now_iso()})
            changes.append(("Rule suggested, waiting for your OK — " if status == "suggested" else "New candidate preference (needs "
                            f"{MIN_SUPPORT - support} more confirmation) — ") + f"{KIND_LABELS.get(kind, kind)}: {value}")
    return changes


def active_preferences() -> list[dict]:
    return db.q("SELECT * FROM preferences WHERE status = 'active' ORDER BY kind, id")


# ---------------------------------------------------------------- applying preferences

def _drop_clause(text: str, phrase: str) -> str | None:
    """“We collect evidence for SOC 2, so audits run on autopilot.” without its last clause, when what is left is still
    a full sentence. None when the phrase is not in a closing “, so ...” / “, and ...” / “, which ...” clause."""
    m = re.search(r",\s+(?:so|and|which|while|because)\b[^,]*$", text, flags=re.I)
    if not m or phrase.lower() not in m[0].lower() or phrase.lower() in text[: m.start()].lower():
        return None
    head = text[: m.start()].rstrip(" ,;")
    return f"{head}." if len(head.split()) >= 6 else None


def apply_preferences(d: DraftStruct, prefs: list[dict]) -> tuple[DraftStruct, list[str]]:
    applied: list[str] = []
    for p in prefs:
        kind, value = p["kind"], p["value"]
        if kind == "greeting":
            d.greeting = value
            applied.append(f"Greeting → “{value}”")
        elif kind == "sign_off":
            d.sign_off = value.replace("\\n", "\n")
            applied.append("Sign-off from memory")
        elif kind == "cta":
            d.cta = value
            applied.append(f"CTA → “{value}”")
        elif kind == "subject_case" and value == "lowercase":
            d.subject = d.subject.lower()
            applied.append("Lowercase subject")
        elif kind == "avoid_sentence":
            before = sum(len(p_) for p_ in d.paragraphs)
            d.paragraphs = [[s for s in para if s.role == "opening" or _similar(s.text, value) < 0.75] for para in d.paragraphs]
            if sum(len(p_) for p_ in d.paragraphs) < before:
                applied.append("Removed a sentence you usually delete")
        elif kind == "avoid_phrase":
            hit = False
            for para in d.paragraphs:
                for s in list(para):
                    if value in s.text.lower():
                        hit = True
                        shorter = _drop_clause(s.text, value)
                        if shorter:
                            s.text = shorter  # keep what the sentence says, lose only the clause with the phrase
                        elif s.role in ("opening",):
                            s.text = re.sub(re.escape(value), "", s.text, flags=re.I).replace("  ", " ").strip()
                        else:
                            para.remove(s)
            if value in d.cta.lower():
                hit = True
                d.cta = re.sub(re.escape(value), "", d.cta, flags=re.I).strip()
            if hit:
                applied.append(f"Avoided “{value}”")
    d.paragraphs = [p_ for p_ in d.paragraphs if p_]
    limit = next((int(p["value"]) for p in prefs if p["kind"] == "max_words" and p["value"].isdigit()), None)
    if limit:
        trimmed = enforce_length(d, limit)
        applied.append(f"Kept under ~{limit} words" + (f" (dropped {trimmed} optional sentence(s))" if trimmed else ""))
    return d, applied


def enforce_length(d: DraftStruct, limit: int) -> int:
    dropped = 0
    order = ["extra", "bridge", "body"]
    while True:
        _, body = d.render("Firstname", "Company", "Sender")
        if word_count(body) <= limit:
            break
        victim = None
        for role in order:
            for para in reversed(d.paragraphs):
                for s in reversed(para):
                    if s.role == role and (s.optional or role in ("extra", "bridge")):
                        victim = (para, s)
                        break
                if victim:
                    break
            if victim:
                break
        if not victim:
            break
        victim[0].remove(victim[1])
        d.paragraphs = [p for p in d.paragraphs if p]
        dropped += 1
    return dropped


# ---------------------------------------------------------------- how far the agent was from what you sent

def disagreement(d: dict) -> int:
    """0 = you sent the agent's draft as it was, 100 = you rewrote all of it. The body counts for most of it."""
    norm = lambda s: re.sub(r"\s+", " ", (s or "").strip())  # noqa: E731
    words = lambda s: norm(s).split(" ")  # noqa: E731
    body = difflib.SequenceMatcher(None, words(d["original_body"]), words(d["body"]), autojunk=False).ratio()
    subject = difflib.SequenceMatcher(None, words(d["original_subject"]), words(d["subject"]), autojunk=False).ratio()
    score = 100 * (0.85 * (1 - body) + 0.15 * (1 - subject))
    return min(100, max(1, round(score))) if score > 0 else 0


def disagreement_over_time(limit: int = 60) -> dict:
    """One point per approved email, oldest first, with the average of the last five beside it."""
    rows = db.q("SELECT d.id, d.kind, d.approved_at, d.disagreement, d.edit_reason, d.outcome, d.subject, d.original_subject, d.body, "
                "d.original_body, c.name AS company FROM drafts d JOIN companies c ON c.id = d.company_id WHERE d.approved_at IS NOT NULL "
                "ORDER BY d.approved_at DESC, d.id DESC LIMIT ?", (limit,))
    points: list[dict] = []
    for r in reversed(rows):
        score = r["disagreement"] if r["disagreement"] is not None else disagreement(r)
        last = [p["score"] for p in points[-4:]] + [score]
        points.append({"id": r["id"], "company": r["company"], "kind": r["kind"], "at": r["approved_at"], "score": score,
                       "average": round(sum(last) / len(last)), "reason": r["edit_reason"], "outcome": r["outcome"]})
    now = points[-1]["average"] if points else None
    before = points[len(points) // 2 - 1]["average"] if len(points) >= 8 else None
    return {"points": points, "now": now, "before": before}


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{4,}", (text or "").lower()))


def similar_corrections(kind: str, about: str, n: int = 3) -> list[dict]:
    """Your past edits to emails most like the one being written: same kind first, then the most shared words."""
    want = _tokens(about)
    out = []
    for r in db.q("SELECT id, kind, subject, original_subject, body, original_body, edit_reason, outcome FROM drafts "
                  "WHERE approved_at IS NOT NULL ORDER BY id DESC LIMIT 200"):
        if r["body"].strip() == r["original_body"].strip() and r["subject"].strip() == r["original_subject"].strip():
            continue
        have = _tokens(r["original_body"] + " " + r["original_subject"])
        shared = len(want & have) / (len(want | have) or 1)
        out.append((shared + (0.3 if r["kind"] == kind else 0), r))
    out.sort(key=lambda x: -x[0])
    return [r for _, r in out[:n]]


def corrections_text(rows: list[dict]) -> str:
    return "\n\n".join(f"The agent wrote:\n{r['original_body'][:900]}\nThey changed it to:\n{r['body'][:900]}"
                       + (f"\nTheir reason: {r['edit_reason']}" if r["edit_reason"] else "")
                       + (f"\nThe prospect's answer was: {r['outcome']}" if r["outcome"] else "") for r in rows)


def record_outcome(message_id: int, label: str) -> None:
    """Note on the email they answered whether it led to a yes or a no."""
    result = {"interested": "yes", "meeting_requested": "yes", "meeting_proposed": "yes", "not_interested": "no", "unsubscribe": "no"}.get(label)
    m = db.one("SELECT company_id FROM messages WHERE id = ?", (message_id,))
    prior = db.one("SELECT draft_id FROM messages WHERE company_id = ? AND direction = 'out' AND id < ? ORDER BY id DESC LIMIT 1",
                   (m["company_id"], message_id)) if m else None
    if prior and prior["draft_id"]:
        db.update("drafts", prior["draft_id"], {"outcome": result})


def wrong_calls(limit: int = 40) -> list[dict]:
    """Everything the agent got wrong, newest first: what you rejected, what was stopped, bounces, and leads you overruled."""
    out = []
    for d in db.q("SELECT d.id, d.company_id, d.rejected_reason, d.updated_at, d.kind, c.name AS company FROM drafts d JOIN companies c "
                  "ON c.id = d.company_id WHERE d.status = 'rejected' ORDER BY d.updated_at DESC LIMIT ?", (limit,)):
        out.append({"kind": "rejected", "label": "Draft you rejected", "company_id": d["company_id"], "company": d["company"],
                    "why": d["rejected_reason"] or "No reason given", "at": d["updated_at"]})
    for e in db.q("SELECT e.company_id, e.summary, e.kind, e.ts, e.detail_json, c.name AS company FROM events e JOIN companies c ON c.id = e.company_id "
                  "WHERE (e.kind = 'gate' AND e.summary LIKE 'Stopped%') OR (e.agent = 'outreach' AND e.kind = 'error') ORDER BY e.id DESC LIMIT ?", (limit,)):
        if e["kind"] == "error" and not (db.loads(e["detail_json"], {}) or {}).get("bounced"):
            continue
        out.append({"kind": "held" if e["kind"] == "gate" else "bounced", "label": "Email held back" if e["kind"] == "gate" else "Email bounced",
                    "company_id": e["company_id"], "company": e["company"], "why": re.sub(r"^Stopped [^:]+: ", "", e["summary"]), "at": e["ts"]})
    for q in db.q("SELECT q.id, q.company_id, q.decision, q.rationale, q.created_at, c.name AS company, (SELECT p.decision FROM qualifications p "
                  "WHERE p.company_id = q.company_id AND p.id < q.id AND p.overridden = 0 ORDER BY p.id DESC LIMIT 1) AS was "
                  "FROM qualifications q JOIN companies c ON c.id = q.company_id WHERE q.overridden = 1 ORDER BY q.id DESC LIMIT ?", (limit,)):
        if q["was"] in ("qualified", "disqualified") and q["was"] != q["decision"]:
            why = re.sub(r"^Overridden by Growth Lead: (.*?)\.( Previous: .*)?$", r"\1", q["rationale"] or "", flags=re.S)
            out.append({"kind": "overruled", "label": "You said it fits" if q["decision"] == "qualified" else "You said it does not fit",
                        "company_id": q["company_id"], "company": q["company"], "why": why, "at": q["created_at"]})
    out.sort(key=lambda x: x["at"], reverse=True)
    return out[:limit]


# ---------------------------------------------------------------- management (Learning screen)

def add_manual(kind: str, value: str) -> int:
    if kind not in KIND_LABELS:
        raise ValueError("Unknown preference type")
    value = (value or "").strip()
    if not value:
        raise ValueError("Value is required")
    if kind == "max_words" and not value.isdigit():
        raise ValueError("Email length must be a number of words")
    key = kind if kind in SINGLE_VALUED else f"{kind}:{value.lower() if kind == 'avoid_phrase' else value}"
    if kind == "avoid_phrase":
        value = value.lower()
    existing = db.one("SELECT id FROM preferences WHERE key = ?", (key,))
    row = {"kind": kind, "value": value, "status": "active", "source": "manual", "support": 0,
           "explanation": "Set by the Growth Lead.", "updated_at": db.now_iso()}
    if existing:
        db.update("preferences", existing["id"], row)
        pid = existing["id"]
    else:
        pid = db.insert("preferences", {"key": key, **row, "evidence_json": None})
    db.log_event("learning", "learning", f"Growth Lead set preference — {KIND_LABELS[kind]}: {value}")
    return pid


def update_pref(pref_id: int, value: str | None, status: str | None) -> None:
    p = db.one("SELECT * FROM preferences WHERE id = ?", (pref_id,))
    if not p:
        raise LookupError("Preference not found")
    fields = {"updated_at": db.now_iso()}
    if value is not None:
        value = value.strip()
        if not value or (p["kind"] == "max_words" and not value.isdigit()):
            raise ValueError("Invalid value")
        fields.update({"value": value, "source": "manual", "explanation": f"Corrected by the Growth Lead (was: {p['value']})."})
    if status is not None:
        if status in ("candidate", "suggested"):  # undo: a rule nobody accepted goes back to where its evidence puts it
            if p["source"] != "learned":
                raise ValueError("Only a rule learned from edits can go back to being a suggestion")
            status = "suggested" if p["support"] >= MIN_SUPPORT else "candidate"
        elif status not in ("active", "disabled"):
            raise ValueError("Status must be active or disabled")
        fields["status"] = status
    db.update("preferences", pref_id, fields)
    db.log_event("learning", "learning", f"Preference updated — {KIND_LABELS.get(p['kind'], p['kind'])}"
                 + (f": {fields.get('value')}" if "value" in fields else f" → {status}"))


def remove_pref(pref_id: int) -> None:
    p = db.one("SELECT * FROM preferences WHERE id = ?", (pref_id,))
    if not p:
        raise LookupError("Preference not found")
    # Keep a tombstone so the same edits do not silently re-learn it.
    db.update("preferences", pref_id, {"status": "removed", "updated_at": db.now_iso()})
    db.log_event("learning", "learning", f"Preference removed — {KIND_LABELS.get(p['kind'], p['kind'])}: {p['value']}")


def reset() -> None:
    db.execute("DELETE FROM preferences")
    db.execute("DELETE FROM edit_observations")
    db.log_event("learning", "learning", "Learning memory reset by the Growth Lead")
