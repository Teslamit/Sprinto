"""Accuracy + latency evaluation for every agent, on a throwaway database (rules engine, no network).

usage (from the project root):  python scripts/evaluate.py [dev|test|all]

The cases live in tests/eval_cases.py. dev = cases used while tuning the rules; test = held-out cases.
"""
import os, re, sys, tempfile, time, statistics, random
from datetime import datetime, timedelta, timezone
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
split = sys.argv[1] if len(sys.argv) > 1 else "all"
tmp = tempfile.mkdtemp()
os.environ.update(SPRINTO_DB_PATH=os.path.join(tmp, "eval.db"), SPRINTO_DISABLE_WORKER="1",
                  SPRINTO_DISABLE_LLM="1", SPRINTO_DISABLE_WEB="1")
# never the real keys or the site password from .env: this run must stay on its own and offline
os.environ.update({k: "" for k in ("SPRINTO_PASSWORD", "HUNTER_API_KEY", "GROQ_API_KEY", "HUBSPOT_ACCESS_TOKEN", "GOOGLE_CLIENT_ID",
                                   "GOOGLE_CLIENT_SECRET", "DATABASE_URL", "TURSO_DATABASE_URL")})
import eval_cases as E
from app import config, db, demo_data, orchestrator as orch
config.reload_settings(); db.init(os.environ["SPRINTO_DB_PATH"])
import app.agents  # noqa  (registers agents)
from app.agents import discovery, replies, scheduling, personalization, approval
from fastapi.testclient import TestClient
from app.main import app


def pick(items):
    if split == "all":
        return items
    return [x for i, x in enumerate(items) if (i % 3 == 2) == (split == "test")]


print(f"=== split: {split} ===")

# ------------------------------------------------------------ reply classification
rows = pick(E.REPLIES)
conf = defaultdict(Counter); ok = 0; t0 = time.perf_counter()
fails = []
for text, want in rows + [(t.replace("'", "\u2019"), w) for t, w in rows if "'" in t]:
    got, _ = replies.rule_classify(text)
    conf[want][got] += 1
    if got == want: ok += 1
    else: fails.append((want, got, text))
n_all = sum(sum(v.values()) for v in conf.values())
dt = (time.perf_counter() - t0) / n_all * 1000
print(f"\n[reply classifier] accuracy {ok}/{n_all} = {ok/n_all:.0%} (incl. curly-apostrophe variants)   ({dt:.2f} ms/reply)")
safety = [r for r in rows if r[1] == "unsubscribe"]
caught = sum(replies.rule_classify(t)[0] == "unsubscribe" for t, _ in safety)
print(f"  opt-out recall {caught}/{len(safety)}")
false_unsub = sum(1 for t, w in rows if w != "unsubscribe" and replies.rule_classify(t)[0] == "unsubscribe")
print(f"  false opt-outs {false_unsub}")
for want, got, text in fails:
    print(f"  MISS want={want:20} got={got:20} {text}")

# ------------------------------------------------------------ time parsing
ref = datetime(2026, 12, 18, 10, 0, tzinfo=scheduling.IST)
rows = pick(E.TIMES); ok = 0; fails = []
for text, want in rows:
    got = scheduling.parse_proposed_time(text, ref)
    got_s = got.astimezone(scheduling.IST).strftime("%Y-%m-%d %H:%M") if got else None
    if got_s == want: ok += 1
    else: fails.append((want, got_s, text))
print(f"\n[time parser] accuracy {ok}/{len(rows)} = {ok/len(rows):.0%}")
for want, got, text in fails:
    print(f"  MISS want={want} got={got}  {text}")

# ------------------------------------------------------------ pipeline: research -> qualify -> contacts -> draft
cases = dict(pick(list(E.COMPANIES.items())))
for dom, c in cases.items():
    demo_data.COMPANIES[dom] = {"name": c["name"], "pages": c["pages"],
                               "contacts": [{"first": "Sam", "last": "Lee", "title": "CTO", "email": f"sam@{dom}",
                                             "status": "valid", "confidence": 90}]}
with TestClient(app) as client:
    t0 = time.perf_counter()
    client.post("/api/discovery/import", json={"text": "\n".join(cases)})
    orch.run_until_idle()
    wall = time.perf_counter() - t0
    tasks = db.q("SELECT agent, status, duration_ms FROM tasks")
    per = defaultdict(list)
    for t in tasks:
        if t["duration_ms"] is not None:
            per[t["agent"]].append(t["duration_ms"])
    print(f"\n[pipeline] {len(cases)} companies, {len(tasks)} tasks, {sum(t['status']=='failed' for t in tasks)} failed, wall {wall:.2f}s")
    for a, v in sorted(per.items()):
        print(f"  {a:12} n={len(v):3}  median {statistics.median(v):7.1f} ms  max {max(v):7.1f} ms")

    ok = 0
    for dom, c in cases.items():
        comp = db.one("SELECT * FROM companies WHERE domain = ?", (dom,))
        q = db.one("SELECT * FROM qualifications WHERE company_id = ? ORDER BY id DESC", (comp["id"],))
        decision = (q or {}).get("decision")
        ev = db.q("SELECT * FROM evidence WHERE company_id = ?", (comp["id"],))
        stage = next((e["claim"] for e in ev if e["category"] == "funding"), "")
        fw_text = " ".join(e["claim"] for e in ev if e["category"] in ("compliance", "audit_prep", "security_review"))
        fw_found = [f for f in c["frameworks"] if f.lower().replace(" ", "") in fw_text.lower().replace(" ", "")]
        st_ok = (c["funding"] is None and not re.search(r"series|seed", stage, re.I)) or (c["funding"] and c["funding"].lower() in stage.lower())
        good = decision == c["expected"]
        ok += good
        print(f"  {'OK ' if good else 'BAD'} {dom:28} want={c['expected']:13} got={decision!s:13} score={q and q['score']}  "
              f"funding={'ok' if st_ok else 'MISS:'+stage[:40]} frameworks={len(fw_found)}/{len(c['frameworks'])}")
    print(f"  qualification accuracy {ok}/{len(cases)}")

    # drafts: grounding + length + placeholders
    drafts = db.q("SELECT d.*, c.domain FROM drafts d JOIN companies c ON c.id = d.company_id WHERE d.kind = 'initial'")
    print(f"\n[personalization] {len(drafts)} drafts")
    for d in drafts:
        evidence = " ".join(e["snippet"] or "" for e in db.q("SELECT snippet FROM evidence WHERE company_id = ?", (d["company_id"],)))
        nums = set(re.findall(r"\d[\d,.]*", d["body"])) - set(re.findall(r"\d[\d,.]*", evidence)) - {"2", "30"}
        words = len(d["body"].split())
        cites = len(db.loads(d["evidence_ids_json"]) or [])
        print(f"  {d['domain']:28} words={words:3} cited={cites} conf={d['confidence']:.2f} "
              f"placeholder={'Y' if '[' in d['body'] else 'n'} ungrounded_numbers={sorted(nums) or '-'}")
        print("     subject:", d["subject"]); print("     open:   ", d["body"].split("\n\n")[1][:160])

    # scheduling: slot validity, 200 random proposals
    scheduling.seed_demo_calendar()
    slots = scheduling.propose_slots(3)
    bad = [s for s in slots if scheduling.violations(datetime.fromisoformat(s["start"]))]
    print(f"\n[scheduling] proposed {len(slots)} slots, {len(bad)} violate rules: {[s['label'] for s in slots]}")
    rnd = random.Random(1); agree = 0; N = 300
    t0 = time.perf_counter()
    for _ in range(N):
        st = datetime.now(timezone.utc) + timedelta(minutes=30 * rnd.randint(0, 2 * 24 * 14))
        st = st.replace(minute=(st.minute // 30) * 30, second=0, microsecond=0)
        v = scheduling.violations(st)
        loc = st.astimezone(scheduling.IST)
        expect_bad = loc.weekday() >= 5 or loc.hour < 10 or (loc + timedelta(minutes=30)).hour > 18 or \
            ((loc + timedelta(minutes=30)).hour == 18 and (loc + timedelta(minutes=30)).minute > 0) or st < datetime.now(timezone.utc) + timedelta(hours=2)
        if expect_bad and not v: print("  MISSED VIOLATION", loc)
        agree += (not expect_bad) or bool(v)
    print(f"  random-time check: {agree}/{N} consistent with weekday/hours/lead-time rules, "
          f"{(time.perf_counter()-t0)/N*1000:.2f} ms/check")
