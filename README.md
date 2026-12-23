# Sprinto AI Growth Agent

An AI growth teammate for Sprinto's Growth Lead. It finds companies that are likely to need compliance automation, checks
each one against your rules, picks the right person, writes a personal email from sourced facts, and waits for you.
After you approve, it sends, reads the reply, offers meeting times, books the call and keeps the CRM up to date.

**Live app:** https://sprinto-nu.vercel.app

## Contents

[Problem](#the-problem) · [Solution](#the-solution-proposed) · [How it works](#how-it-works) · [How each agent works](#how-each-agent-works) · [Important features](#important-features) ·
[Screens](#screens) · [Run it](#run-it) · [Deploy to Vercel](#deploy-to-vercel) · [Tests](#tests-and-evaluation) ·
[Architecture](#architecture) · [Limits](#good-to-know)

## The problem

Sprinto sells to companies that suddenly need a security certificate, often because a large customer asked for one.
Reaching them at the right moment by hand is hard:

- **Finding companies is slow.** The signs that a company needs compliance are spread over news, websites and job pages.
- **Emails feel generic.** Writing something personal to the right person takes research that rarely gets done.
- **AI that sends by itself is risky.** One wrong claim, or one email to somebody who opted out, harms your name.
- **Replies get lost.** Answers, meeting times and CRM notes live in different places.

## The solution proposed

One agent that does the research, the writing and the follow-through, and leaves every decision to send with you.

| Problem | What Sprinto does |
|---|---|
| Finding companies is slow | **It finds and scores them.** Sprinto reads those sources and gives every company points for six rules you can change. |
| Emails feel generic | **It writes from facts.** It picks the person who owns compliance and uses only facts it found, each with its link. |
| AI that sends by itself is risky | **You approve every email.** Nothing leaves without your click, and an opt-out always stops the emails. |
| Replies get lost | **It carries on to the call.** It reads the reply, writes an answer with free times, books the call and updates the CRM. |

| Light | Dark |
|---|---|
| ![Overview with live results, light theme](docs/screenshots/overview-light.webp) | ![Overview with live results, dark theme](docs/screenshots/overview-dark.webp) |

*Every company and person in these screenshots is fictional demo data.*

## How it works

Twelve steps in four stages. Blue steps are done by the agent. Yellow steps wait for you.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/process-dark.svg">
  <img src="docs/process-light.svg" alt="Find the companies: find, read the website, score the fit. Write the first email: find the person, write the email, you approve, and your edits teach the agent. Handle the reply: send, read the reply, write the answer. Book the call: you approve, book the call, update the CRM." width="100%">
</picture>

<details>
<summary>The same process as one chart</summary>

```mermaid
flowchart LR
  A[Find companies] --> B[Read the website]
  B --> C[Score the fit]
  C -->|top 3| D[Find the person]
  D --> E[Write the email]
  E --> F{{You approve}}
  F --> G[Send]
  G --> H[Read the reply]
  H --> I[Write the answer]
  I --> J{{You approve}}
  J --> K[Book the call]
  K --> L[Update the CRM]
  F -. your edits .-> M[Learn]
  M -. better drafts .-> E
```

</details>

### Who does what

| Step | The agent | You |
|---|---|---|
| 1. Find | Reads funding news, or takes websites you paste, a CSV or demo companies | Choose the source and press the button |
| 2. Research | Reads the homepage and up to four more public pages, and keeps each fact with its exact sentence and link | Nothing |
| 3. Qualify | Scores the company out of 100 on six rules | Decide the borderline ones |
| 4. Contact | Scores the people Hunter.io finds and chooses the best one | Pick someone else if you like |
| 5. Draft | Writes a short email that uses only stored facts | Read it, edit it or ask for a new version |
| 6 and 7. Send | Sends the approved text, and nothing else | **Approve and send** |
| 8 to 10. Reply | Labels the reply, shows the words that decided it, and writes an answer | **Approve and send** the answer |
| 11. Meeting | Offers free times, books the chosen one and invites the prospect | Prepare with the brief |
| 12. CRM | Copies the company, person, emails and meeting to HubSpot | Nothing |
| Always. Learn | Notices what you keep changing and applies it to new drafts | Accept or remove a rule |

With no reply, a follow-up is drafted 3, 7 and 14 working days after the first email. It also needs your approval.

## How each agent works

| Agent | What it does | How it stays honest |
|---|---|---|
| **Company Finder** | Reads TechCrunch and Google News, one week at a time, until enough companies fit | A website counts only if its homepage names the company and matches the headline. Unconfirmed ones are skipped, never guessed |
| **Research** | Turns public pages into facts and careful conclusions | A quote must really appear on the cited page. `robots.txt` is respected |
| **Qualification** | Judges each rule, then code adds up the score | Every verdict must point to stored evidence |
| **Contact** | Searches Hunter.io for the right role and scores each person | Nobody below the pass mark is chosen. No address is invented |
| **Personalization** | Writes the first email | A number that is not in the evidence is not allowed in the email |
| **Approval gate** | Checks the email again when you open, approve and send it | The database itself refuses to send a text that was not approved |
| **Reply Intelligence** | Sorts replies into ten labels and chooses the next step | An opt-out always wins, whatever the model says. Replies are read twice |
| **Scheduling** | Finds free times and books calls | Rules are plain code, checked against Google Calendar before anything is offered |
| **CRM** | Keeps a local record and copies it to HubSpot | A repeated sync updates the same record |
| **Learning** | Turns repeated edits into rules | A change must appear in two approved emails before it is suggested |

The writing and reading use **Groq** (`openai/gpt-oss-120b`). Without a key, or while Groq is busy, built-in rules do the same
job and the app says so. The model never decides approvals, opt-outs, scores, meeting rules or what gets sent.

## Important features

### Nothing leaves without you

- The click on **Approve and send** is the approval, and the email leaves at once.
- The approved text is stored as a fingerprint. If a single character changes afterwards, it needs a new approval.
- Before sending, the app checks for passed or taken times, wrong company names, prices, guarantees and unfilled gaps.
- Offered times that have passed are replaced when you open the email, so you read the exact text that goes out.
- If the mail server does not confirm an email, the app asks you what happened. It never sends it twice by itself.

| Light | Dark |
|---|---|
| ![Approvals, light theme](docs/screenshots/approvals-light.webp) | ![Approvals, dark theme](docs/screenshots/approvals-dark.webp) |

### Is this company a good fit?

A company needs **65 of 100 points**. From 40 to 64 you decide. Weights and pass mark can be changed in Settings.

| Rule | Points |
|---|---|
| B2B SaaS business (must-have) | 25 |
| Enterprise customers | 20 |
| Security and compliance pressure | 20 |
| Series A to C funding | 15 |
| Enterprise or market expansion | 10 |
| Security or compliance hiring | 10 |

### Who gets the email?

Everyone Hunter.io returns is scored too. A person needs **60 of 100 points**; from 50 they are kept as a backup.

| Rule | Points |
|---|---|
| Owns security or compliance | 35 |
| Can approve the budget | 25 |
| Seniority | 15 |
| Right role for the company's size | 10 |
| Still works there | 10 |
| Name and title confirmed | 5 |

Only the **top 3** companies of a search or a pasted list get a person and an email automatically (`TOP_PICKS` in
`app/config.py`). The others keep a **Find contact** button, so no Hunter credits are wasted.

| Light | Dark |
|---|---|
| ![Settings, light theme](docs/screenshots/settings-light.webp) | ![Settings, dark theme](docs/screenshots/settings-dark.webp) |

### One fixed address while you test

Every email and calendar invitation goes to one address, `FIXED_RECIPIENT` in `app/config.py`, never to the real prospect.
Replies are matched by the email conversation, then by the company name in the subject. A reply that fits more than one
company is left alone. Set the constant to `None` to write to the real people.

### Meetings that follow the rules

30 minutes, weekdays, 10:00 to 18:00 IST, never back to back, and never on top of something in your calendar. The
prospect can answer with a time or use their own booking link.

| Light | Dark |
|---|---|
| ![Meetings, light theme](docs/screenshots/meetings-light.webp) | ![Meetings, dark theme](docs/screenshots/meetings-dark.webp) |

### Live results

The top of the Overview shows the whole loop and updates by itself: companies that fit, the email to review, the counters,
each conversation, how the last reply was read, the action log, the meetings and two disagreement scores. One shows how far
your version is from the draft, the other how far apart two readings of the same reply are. Below are four proofs, including
the AI cost of each booked meeting. That figure uses list prices, so it is an estimate and not a bill.

### Built to feel quick

| Part | What makes it quick |
|---|---|
| Approve and send | No countdown. The calendar is asked once per click |
| Company search | The next week's news and websites are read while this week's companies are scored |
| Meeting times | One look at the calendar for the whole period instead of one for every time |
| Opening pages | Data loads together with the page, and a link starts loading when the pointer rests on it |

Pages that only show the calendar may reuse a reading for up to 30 seconds. Approving, sending and booking always ask again.

## Screens

| | Light | Dark |
|---|---|---|
| **Pipeline** | ![Pipeline, light theme](docs/screenshots/pipeline-light.webp) | ![Pipeline, dark theme](docs/screenshots/pipeline-dark.webp) |
| **Company** | ![Company, light theme](docs/screenshots/company-light.webp) | ![Company, dark theme](docs/screenshots/company-dark.webp) |
| **Inbox** | ![Inbox, light theme](docs/screenshots/inbox-light.webp) | ![Inbox, dark theme](docs/screenshots/inbox-dark.webp) |
| **Learning, Tests** | ![Learning, Tests, light theme](docs/screenshots/tests-light.webp) | ![Learning, Tests, dark theme](docs/screenshots/tests-dark.webp) |

The other pages are Discovery, Agent activity and Integrations.

## Run it

```powershell
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000 and click **Load demo companies** to see the whole process on ten fictional companies.

Optional: copy `.env.example` to `.env` and add your keys. Everything works without them, in a clearly labelled demo or
rules mode. Nothing simulated is ever shown as real.

| Service | Used for | Without it |
|---|---|---|
| Groq | Reading and writing | Built-in rules |
| Hunter.io | Finding people and work emails | Demo directory for demo companies; otherwise add a contact yourself |
| Google (one sign-in) | Gmail and Calendar | Practice outbox and practice calendar |
| HubSpot | CRM copy | Local record only |
| Neon (Postgres) | Shared, lasting data on Vercel | Local SQLite file |

## Deploy to Vercel

The repo deploys as-is: Vercel finds the FastAPI app in `app/main.py`, installs `requirements.txt`, uses Python
from `.python-version`, and serves `static/` from its CDN. `vercel.json` sets a 180 s function limit, so a slow AI answer is never cut off halfway.

1. Import the GitHub repo in Vercel (no build settings to change).
2. Add the keys you use under **Settings → Environment Variables**: `HUNTER_API_KEY`, `GROQ_API_KEY`,
   and the Gmail, Google Calendar and HubSpot values from `.env.example`. Gmail also needs `SPRINTO_PASSWORD` on a public site. `.env` is never uploaded.
3. Deploy and open the site. Click **Load demo companies** or import your own list.

How it behaves on Vercel (detected from the `VERCEL` variable Vercel sets):

- **Agents keep working while the page is open.** Vercel pauses an instance between requests, so while agents
  have work the page holds one request open (`/api/worker/keepalive`). A company search gives a sign of life every two
  seconds; if its instance stops, another one carries on from the last saved point. Close the tab mid-run and the work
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

## Tests and evaluation

```powershell
pip install -r requirements-dev.txt
python -m pytest -q
python scripts/evaluate.py all
python scripts/bench_http.py
```

| Check (23 December 2026) | Result |
|---|---|
| Automated tests on SQLite | 289 passed |
| Automated tests on Postgres | 291 passed |
| Practice replies read correctly by the built-in rules | 68 of 68 |
| Opt-outs caught, and false opt-outs | 6 of 6, and 0 |
| Practice companies judged correctly | 10 of 10 |
| Random meeting times checked against the rules | 300 of 300 |

`evaluate.py` runs offline with the built-in rules, so these numbers describe the rules and not the AI model. In the app,
**Learning → Tests** runs the practice cases again with your own weights. `bench_http.py` needs a running server.

## Architecture

| Layer | What it is |
|---|---|
| `app/orchestrator.py` | Lasting task queue and state machine: retries, cancelling, resuming after a restart, allowed status changes |
| `app/agents/` | One module for each agent |
| `app/integrations/` | Websites, Hunter.io, Gmail (or SMTP and IMAP), Google Calendar, HubSpot, and their demo versions |
| `app/llm.py` | Groq with structured answers, and the cost of each call |
| `app/db.py` | SQLite locally, Postgres on Vercel. The approval gate is also enforced here |
| `static/` | Single-page app in plain JavaScript and CSS, with no build step |

## Good to know

- Some websites refuse automated readers. Those companies are marked and the rest of the run carries on.
- Public holidays are not skipped yet when times are offered.
- The number of people found depends on your Hunter.io credits.
- Google sign-in works only for the accounts allowed in your own Google Cloud project.
- [VALIDATION.md](VALIDATION.md) is the first test report, from 18 December 2026. The table above is newer.
