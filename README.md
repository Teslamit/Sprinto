# Sprinto AI Growth Agent

An AI growth teammate for Sprinto's Growth Lead. Give it a list of company websites and it researches each
company, qualifies it against a configurable ICP rubric, finds the right decision-maker, and drafts a personalised
email grounded in sourced evidence. Nothing is sent until you approve it. After outreach it triages replies, arranges
meetings within strict scheduling rules, keeps the CRM record current, and learns from the edits you make.

```
company list → research → qualification → contact → draft → YOUR APPROVAL → send → reply triage → meeting → CRM
                                                         ↑                                                   │
                                                         └──────────── learning from your edits ─────────────┘
```

## Run it

```powershell
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000 and click **Load demo companies** to see the whole workflow on ten fictional companies.

Optional: copy `.env.example` to `.env` and add credentials (Groq, Hunter.io, Gmail, Google Calendar, HubSpot).
Anything not configured runs in a clearly labelled demo, local or rules mode. Nothing simulated is ever presented
as real.

Run the tests:

```powershell
pip install -r requirements-dev.txt
python -m pytest -q
```

## Deploy to Vercel

The repo deploys as-is: Vercel finds the FastAPI app in `app/main.py`, installs `requirements.txt`, uses Python
from `.python-version`, and serves `static/` from its CDN. `vercel.json` sets a 180 s function limit, so a slow AI answer is never cut off halfway.

1. Import the GitHub repo in Vercel (no build settings to change).
2. Add the keys you use under **Settings → Environment Variables**: `HUNTER_API_KEY`, `GROQ_API_KEY`,
   and the Gmail, Google Calendar and HubSpot values from `.env.example`. Gmail also needs `SPRINTO_PASSWORD` on a public site. `.env` is never uploaded.
3. Deploy and open the site. Click **Load demo companies** or import your own list.

How it behaves on Vercel (detected from the `VERCEL` variable Vercel sets):

- **Agents keep working while the page is open.** Vercel pauses an instance between requests, so while agents
  have work the page holds one request open (`/api/worker/keepalive`). Close the tab mid-run and the work
  resumes the next time the page is open.
- **Connect a database for lasting, shared data.** Without one, each server instance keeps its own temporary
  file in `/tmp`, so visitors can see different data and it resets when Vercel recycles an instance. In Vercel,
  open the project → Storage → your Neon (Postgres) database → Connect Project, then redeploy. That sets
  `DATABASE_URL`, which the app picks up; it creates its tables on first start. Turso also works
  (`TURSO_DATABASE_URL` + `TURSO_AUTH_TOKEN`). Integrations shows which database is in use. Locally nothing
  changes: with neither set, the app uses `data/sprinto.db`.
- **Region: Singapore (`sin1`), set in `vercel.json`.** The servers and the database must be in the same region,
  because one page makes several database calls in a row. Neon has no Mumbai region; Singapore is the closest
  (about 90 ms from India, against about 270 ms for US East). Create the Neon database in Singapore too.

Measure accuracy on the held-out cases, and per-agent latency (no network needed):

```powershell
python scripts/evaluate.py all
```

Time every API endpoint against a running server:

```powershell
python scripts/bench_http.py
```

## How it works

| Layer | What it is |
|---|---|
| `app/orchestrator.py` | Persistent task queue and state machine: retries with backoff, cancellation, resume after restart, enforced status transitions |
| `app/agents/` | One module per agent: discovery, research, qualification, contacts, personalization, approval/outreach, replies, scheduling, CRM, learning, follow-ups |
| `app/integrations/` | Adapters: website fetch, Hunter.io, Gmail (or SMTP and IMAP), Google Calendar, HubSpot, plus demo equivalents |
| `app/llm.py` | Groq through its HTTP API with structured (JSON-schema) outputs. Without a key, agents use their deterministic rules engines and label their output `rules` |
| `app/db.py` | SQLite (WAL) database: companies, evidence, qualifications, contacts, drafts, versions, messages, meetings, CRM syncs, preferences, events |
| `static/` | Dependency-free single-page UI with its own design system (`styles.css`) |

**The LLM never gets the final say on business rules.** Approval gates, opt-outs, scheduling constraints, state
transitions, deduplication and scoring are plain code. Model output is checked before it is used:
- a quoted fact must appear on the cited page;
- a criterion verdict must cite stored evidence;
- a draft may not contain numbers that are absent from the evidence;
- an explicit opt-out phrase overrides any classification.

## Live results and the fixed address

The top of the Overview shows the whole loop in one section: companies that fit, the email to review, four counters, the
conversations with their full email chain, how the agent read the last reply, the action log, the meetings and the
disagreement score. It updates by itself. Connected Gmail is checked every 15 seconds while the app is open.

Every email and every calendar invitation goes to one address, `FIXED_RECIPIENT` in `app/config.py`, never to the real
person. Replies from that address are matched to a company by the email conversation, then by the company name in the
subject. A reply that fits more than one company is left alone. With real sending on, demo companies also use the
connected calendar. Set the constant to `None` to write to the real people.

From a list of more than three websites, all are read and scored, and only the best three get a prospect search and an email
(`TOP_PICKS` in `app/config.py`). The others keep a **Find contact** button. A company uses at most two Hunter searches.

**Who gets the email.** Everyone Hunter returns is scored out of 100 on six rules (`app/agents/contact_rubric.py`): owns
security or compliance 35, can approve the budget 25, seniority 15, right role for the company's size 10, still works
there 10, name and title confirmed 5. The first person on the ladder with 60 points or more is chosen. People below that
are kept as backups and never chosen by the agent. The weights and the pass mark are in Settings, under Good fit.
Practice companies and people test both rubrics in Learning, under Tests (`app/agents/rubric_evals.py`).

The disagreement score reads each reply a second time with another Groq model (`SPRINTO_SECOND_MODEL`) that is not told the
first answer. Without Groq, or when it is busy, a weighted word check does the second reading, and the box says so.

Under the eight boxes are four proofs: websites you checked, companies where your judgement matched the score, emails the
gate stopped, and the AI cost of each booked meeting. The rupee figure uses list prices and `RUPEES_PER_DOLLAR` in
`app/config.py`, so it is an estimate, not a bill.

## Screens

Overview · Discovery (paste, CSV, news RSS, demo) · Pipeline · Company workspace (qualification, evidence,
outreach, activity) · Approvals · Inbox · Meetings · Agent activity · Learning & memory · Integrations · Settings
(ICP rubric, sender, scheduling, follow-ups).

See `VALIDATION.md` for what was tested and what remains unverified.
