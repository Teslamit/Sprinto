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
        status = "active" if support >= MIN_SUPPORT else "candidate"
        existing = db.one("SELECT * FROM preferences WHERE key = ?", (key,))
        evidence = {"draft_ids": drafts, "observations": len(obs)}
        if existing:
            if existing["source"] == "manual":
                continue
            new_status = existing["status"] if existing["status"] in ("disabled", "removed") else status
            if existing["status"] != new_status and new_status == "active":
                changes.append(f"Preference now active — {KIND_LABELS.get(kind, kind)}: {value}")
            db.update("preferences", existing["id"], {"value": value, "status": new_status, "support": support,
                                                      "explanation": explanation, "evidence_json": db.dumps(evidence),
                                                      "updated_at": db.now_iso()})
        else:
            db.insert("preferences", {"key": key, "kind": kind, "value": value, "status": status, "support": support,
                                      "source": "learned", "explanation": explanation,
                                      "evidence_json": db.dumps(evidence), "updated_at": db.now_iso()})
            changes.append(("Preference now active — " if status == "active" else "New candidate preference (needs "
                            f"{MIN_SUPPORT - support} more confirmation) — ") + f"{KIND_LABELS.get(kind, kind)}: {value}")
    return changes


def active_preferences() -> list[dict]:
    return db.q("SELECT * FROM preferences WHERE status = 'active' ORDER BY kind, id")


# ---------------------------------------------------------------- applying preferences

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
                        if s.role in ("opening",):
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
        if status not in ("active", "disabled"):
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
