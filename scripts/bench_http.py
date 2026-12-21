"""Time every read endpoint on a running server.

usage: start the app, then  python scripts/bench_http.py [base_url]
"""
import statistics, time, httpx

import sys
B = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
c = httpx.Client(base_url=B, timeout=30)
companies = c.get("/api/companies").json()
drafts = c.get("/api/drafts").json()
cid = companies[0]["id"]
did = drafts[0]["id"] if drafts else None
paths = ["/", "/static/app.js", "/static/styles.css", "/api/overview", "/api/meta", "/api/runs", "/api/tasks",
         "/api/companies", "/api/companies?q=ledger", "/api/companies?sort=score", f"/api/companies/{cid}",
         "/api/drafts", "/api/inbox", "/api/meetings", "/api/meetings/slots", "/api/calendar/busy",
         "/api/activity", "/api/agents", "/api/learning", "/api/settings", "/api/integrations",
         "/api/discovery/candidates", "/api/demo/reply-templates"]
if did:
    paths.append(f"/api/drafts/{did}")
rows = []
for p in paths:
    ts = []
    for _ in range(15):
        t = time.perf_counter(); r = c.get(p); ts.append((time.perf_counter() - t) * 1000)
    ts.sort()
    rows.append((p, r.status_code, statistics.median(ts), ts[int(len(ts) * .9) - 1], len(r.content)))
print(f"{'endpoint':42} code  p50ms  p90ms   bytes")
for p, s, m, p9, n in sorted(rows, key=lambda x: -x[2]):
    print(f"{p:42} {s}  {m:6.1f} {p9:6.1f} {n:7}")
