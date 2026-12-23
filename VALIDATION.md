# Validation report — Sprinto AI Growth Agent

Date: 18 Dec 2026 · Environment: Windows 11, Python 3.14, rules engine (no `GROQ_API_KEY` configured)

## 1. Starting point (audit)

The project folder was empty, and on request the app was built from scratch. Nothing existing was reused or
repaired; every component below is new. Stack: FastAPI + SQLite + a dependency-free JS frontend. SQLite was chosen
over PostgreSQL because this is a single-team tool and needs no server; the data layer is isolated in `app/db.py`.

| Component | Status now | How it was verified |
|---|---|---|
| Discovery (paste, CSV, RSS, demo) | Working | Automated tests + browser |
| Company research | Working: demo pages and live HTTPS | Tests on demo pages; manual live run on posthog.com and sprinto.com |
| ICP qualification (configurable rubric) | Working, explainable | Automated tests + browser |
| Contact discovery | Demo directory working; Hunter.io adapter **unverified** | Tests on demo; no Hunter key available |
| Personalization | Rules composer working; Groq path tested with a fake model only | Automated tests |
| Human approval gate | Working | Tests + browser (approve & send) |
| Reply intelligence | Working (rules); Groq path tested with a fake model only | Automated tests + browser |
| Scheduling | Working on the demo calendar; Google adapter **unverified** | Automated tests + browser |
| CRM | Local record working; HubSpot adapter tested with test doubles only | Automated tests |
| Learning & memory | Working, persistent, applied to new drafts | Automated tests |
| Orchestration (retry, cancel, resume) | Working | Automated tests |
| UI and design system | All 11 screens built | Browser walkthrough, mobile overflow check |

## 2. Automated tests: `python -m pytest -q` → **93 passed, 0 failed** (72 original + 21 added in the accuracy pass, §7)

| Feature | Test | Result |
|---|---|---|
| Normalisation | Valid and invalid URLs (spaces, ftp, IP, localhost, bare words) | Pass |
| Deduplication | Duplicates within a batch and against the pipeline | Pass |
| CSV | Header file, bare lines, empty, blank, binary, missing URL column, header only | Pass |
| RSS discovery | Mocked feed → candidates; nothing created until a domain is confirmed | Pass |
| Pipeline | 10 demo companies reach the expected states (6 qualified, 3 not a fit, 1 needs review) | Pass |
| Evidence | Every fact's snippet appears verbatim on its cited page; every inference cites facts | Pass |
| Accuracy | "In progress" claims exclude frameworks already completed | Pass |
| Qualification | Every met/partial verdict cites evidence; required-criterion fail, funding out of range, needs-review | Pass |
| Contacts | Contextual choice (compliance lead vs CTO); demo emails never marked truly verified | Pass |
| Drafts | Each cites evidence from its own company | Pass |
| No-signal company | Placeholder opening that blocks approval instead of an invented hook | Pass |
| Approval | Send without approval → 409 and a "blocked" event; duplicate send → 409 | Pass |
| Approval | Editing after approval revokes it; empty or short edits rejected; placeholders block approval | Pass |
| Regenerate | Shorter has fewer words; formal changes greeting and sign-off; unknown instruction → 422 | Pass |
| Learning | One edit → candidate only; two matching edits → active; the next draft applies greeting, CTA and length | Pass |
| Learning | Disable stops it applying; removal is not re-learned; manual preference applied; reset clears | Pass |
| Replies | 10-label classifier table; duplicate reply → 409; reply before outreach → 422 | Pass |
| Opt-out | Status final; drafts withdrawn; follow-up, send, booking and re-research all blocked | Pass |
| Reply routing | Not interested → closed; out of office → nurture with the correct follow-up date; objection and question → human | Pass |
| Scheduling | Weekend, before 10:00, ending after 18:00, past, conflict, back-to-back, demo busy block all rejected | Pass |
| Scheduling | Book, reschedule, invalid reschedule, cancel; parsing of proposed times | Pass |
| Scheduling | Prospect's valid time is held as tentative and confirmed only when the reply is sent | Pass |
| Scheduling | Prospect proposes a weekend → counter-offer with valid slots, nothing held | Pass |
| Follow-ups | Sweep marks due; no duplicate follow-up draft; sending returns status to Contacted | Pass |
| Failures | Research failure → 3 attempts with backoff → failed with stage recorded → retry re-queues | Pass |
| Failures | Live domain with web disabled fails gracefully | Pass |
| Cancel / resume | Cancelling a run stops queued tasks; resume completes; a task interrupted mid-run is re-queued on restart | Pass |
| Idempotency | Enqueuing the same work twice creates one task | Pass |
| LLM guardrails (fake model) | Fabricated quote discarded; inference without a basis dropped; uncited verdict downgraded | Pass |
| LLM guardrails (fake model) | Draft with an invented "87%" falls back to rules; model mislabelling an opt-out is overridden | Pass |
| LLM timeout | Every agent falls back to rules and the pipeline still completes | Pass |
| CRM | Recorded as local-only with no CRM connected; HubSpot failure retried 3× and recorded, business state unaffected; success recorded | Pass |
| Persistence | Metrics identical after the database is reopened | Pass |
| Settings | Invalid rubric → 422; a stricter threshold re-qualifies a company as not a fit | Pass |
| API | Every endpoint behind every screen returns 200; missing records return 404 | Pass |

## 3. End-to-end in the browser (real UI, running server)

Completed:
- Loaded the demo companies and watched live run progress.
- Imported a list with a duplicate, an invalid entry and a site with no pages; got "1 added · 2 duplicate · 1 invalid", and the failing company showed as Failed with Retry.
- Edited a draft and used Approve & send; the send was simulated and labelled as such.
- Simulated a "send me times" reply. It was classified as Meeting requested, and a reply offering three rule-compliant slots (IST) was drafted for approval.
- Restarted the server; all state persisted.
- Checked every screen at desktop width and at 375 px: no horizontal overflow and no console errors (the only error logged came from the deliberate server restart).

Also verified through the API rather than by clicking: booking, rescheduling and cancelling meetings, and learning across two edits (covered by the tests above).

## 4. Live web research (manual check, not in the automated suite)

- **posthog.com** — first run: 4 real pages fetched, 19 sourced facts, B2B SaaS, score 65 → qualified. It then stopped at "No contact found" because Hunter.io isn't connected (correct).
- **sprinto.com** — returned HTTP 403 to the crawler. The agent recorded a clean failure without retrying.
- Without Groq, the rules extractor picks up some noisy facts on real sites (e.g. "Your procurement team will genuinely thank you" counted as a security signal). The Groq path is meant to improve precision, but it has **not been verified** with a real key.

## 5. Not verified (needs credentials or hardware)

| Integration | State |
|---|---|
| Groq API | Adapter written from the Groq API docs (strict structured outputs). Exercised only against a stand-in server. **Never called the real API.** |
| Hunter.io | Adapter written; **untested** against the real service |
| SMTP delivery | Adapter written and gated behind `OUTREACH_LIVE_SEND=true`; **untested**. All sends in this session were simulated |
| Google Calendar | Same Google sign-in as Gmail. Busy times, booking, moving, cancelling and invitations are tested against a stand-in for Google (`tests/test_google_calendar.py`). With a real account, the sign-in and reading busy times work; **booking and invitations are not yet tested with one** |
| HubSpot | Tested with test doubles only; real API **untested** |
| Gmail | Sign in with Google, sending in the same conversation and reading replies are tested against a stand-in for Google (`tests/test_gmail.py`). With a real account, the sign-in and reading the mailbox work; **sending is not yet tested with one** |
| Inbound email | Read from Gmail, or over IMAP. **Not yet tested with a real mailbox**. "Simulate reply" (labelled) and `POST /api/companies/{id}/replies` still work |

## 6. Known limitations

- Single-user local tool: no login or permissions.
- "Time saved" is an estimate (fixed minutes per completed agent task) and is labelled as one.
- Reply drafts for scheduling use fixed templates. Objection and question replies use Groq's suggestion only when a key is configured.
- Funding stage is detected only when the company's own pages mention it; there is no external funding data source.
- The background worker polls SQLite every 0.4 s. That's fine at this scale; a larger deployment would want Postgres and a proper queue.

## 7. Accuracy and latency pass (18 Dec 2026, second session)

Method: a held-out evaluation set (`tests/eval_cases.py`) written separately from the demo data the rules were built
on — 54 reply texts across all 10 labels, 18 proposed-time phrasings and 10 new fictional companies. Each list was split
by a fixed rule into **dev** (used while fixing) and **test** (scored only after the fixes). Re-run any time with
`python scripts/evaluate.py [dev|test|all]` (rules engine, no network).

### Accuracy

| Agent | Before (dev) | After (dev) | Held-out test after fixes |
|---|---|---|---|
| Reply classifier | 26/36 = 72%; **opt-out recall 2/4** | 36/36; opt-out 4/4 | 18/18; opt-out 2/2; 0 false opt-outs |
| Proposed-time parser | 10/12 = 83% ("noon", "30th" missed) | 12/12 | 6/6 |
| ICP qualification | 6/7 (trucking company → review) | 7/7 | **2/3** → fixed → 3/3 (see note) |
| Scheduling rules | 300/300 random times consistent; proposed slots never violate rules | same | same |

Note on honesty: the held-out qualification split caught a real miss (a consumer snack-subscription site went to
review instead of not-a-fit). The consumer signals were then extended, so that one case is **no longer held out**.
All other test-split numbers were measured before any change touched them. Curly apostrophes (’), which real mail
clients send, are now normalised; every reply case is also scored in that form.

### Latency

| Measure | Result |
|---|---|
| Every read API endpoint (running server, 15 calls each) | p50 0.9–3.3 ms, p90 ≤ 4.2 ms |
| Full pipeline, 10 companies, demo pages | 1.1–1.5 s wall; research ≈ 40–60 ms, qualify ≈ 15 ms, contacts ≈ 17 ms, draft ≈ 15 ms per company |
| Reply classification (rules) | < 0.2 ms per reply |
| Live research, real sites (posthog.com, linear.app, cal.com) | **before: 1.3 / 5.7 / 1.9 s → after: 1.2 / 1.8 / 1.9 s** (sub-pages now fetched in parallel); same decisions and scores |

Per-agent p50/p90 latency is now recorded on every task (`tasks.duration_ms`) and shown under Agent activity → Agents.

### Defects found and fixed

| Area | Defect | Fix |
|---|---|---|
| Replies (safety) | "Do not contact me again", "Opt me out" not recognised as opt-outs | Broader opt-out patterns; opt-out safety net uses the same normalisation |
| Replies | "Could we meet Monday at 2:30pm?" → unclear; generic "what times work?" → product question | A parsable day + time is a proposal; more meeting-request phrasings |
| Scheduling (privacy) | Counter-offer emails quoted the user's private calendar ("conflicts with “pipeline review” (mon 21 dec…)") | Prospect-safe reasons only ("I already have something booked around then") |
| Drafts | Repeated the opening fact ("SOC 2 is in progress. I also saw you mention SOC 2.") | Supporting facts that only repeat the opening are skipped |
| Drafts | Offered a "20-minute walkthrough" while meetings are booked for 30 minutes | CTA says 30 minutes |
| Research | Non-software businesses with no signals went to review; noisy duplicate evidence on real sites | Non-software business signals (kept narrow: "software for restaurants" is still SaaS); max 2 copies of a generic claim |
| UI (live updates) | Runs finishing between two polls stayed "running · 0/10 · Queued" until a reload | Pages keep refreshing for a few polls after work stops or after any action that queues work |
| UI (Approvals) | At ≤ 1180 px the evidence panel slid over the sticky queue; Approve & send was below the fold | Evidence stays under the editor; the action bar is sticky |
| UI (Inbox) | Newest reply was below the long first email | Older messages collapse to one line |
| UI | Toasts covered the Approve & send button; failed companies said "Retry" without the reason | Toasts at the top; error shown in Pipeline and Overview |
| UI (Settings) | Every rubric row listed all 14 evidence categories | Selected signals shown with remove; "Add signal" menu |

### User-journey improvements

- Overview shows the path from import to meeting (import → research → review & send → replies → meeting) with the
  next step highlighted. It hides once the first meeting is confirmed.
- A finished run says what it produced ("6 drafts ready · 3 not a fit · 1 needs you") with a **Review drafts** button.
- "Needs your attention" lists replies first (a prospect is waiting) and no longer lists a company twice.

Re-verified in the browser: the demo run, a failing import, approve & send, a reply with a clashing time leading to a
counter-offer, then a valid time leading to a tentative hold and a confirmed meeting. All pages were checked at 375 px with no horizontal overflow.

Not changed: suggested slots can fall on public holidays (e.g. Fri 25 Dec); the spec only requires weekdays.

## 8. UI and journey pass (18 Dec 2026, third session)

- **Signature element — the deal path.** Every company shows where it is on Research → Qualify → Contact → Draft →
  Send → Reply → Meeting, and whose move it is (agent working, waiting on you, blocked, stopped). Full stepper on the
  company page, a compact track in every pipeline row, and the same path explains the product on the first-run screen.
- **Motion with a job.** The path draws itself once on arrival; an approved email tilts back and lifts away as it is
  sent (3D), its queue row folds shut and the next draft is dealt in; a rejected draft drops away; the sidebar badge
  pops when new work arrives; a running import's progress bar sweeps. Background refreshes never replay motion, and
  `prefers-reduced-motion` turns all of it off.
- **Alignment.** Fixed-width status column in "Needs your attention"; stage pills and tracks align in the pipeline;
  page titles and their tags share a baseline; the Approvals editor keeps full width up to 1360 px; lists can no
  longer push past their cards; the email action bar wraps on phones.
- **Journey.** First-run screen shows what the agent does and which steps are yours; Approvals supports J / K to move
  through the queue and Ctrl+Enter from anywhere; Discovery lists only imports; inbox rows show "Meeting booked" once
  booked; meeting statuses are capitalised; "companies" plural fixed; tags are sentence case.
- **Type.** Native Segoe UI Variable (Windows 11) / SF (macOS) text and display faces; no web-font request.

Verified in the browser at 1280 px, 768 px and 375 px: no horizontal overflow on any screen. The send animation was
checked by triggering it on the editor without sending, so no demo data was changed. 93 tests pass.

## 9. Live results section (23 Dec 2026)

Checked in the browser on a copy of the data with a stand-in Google: every email and the calendar invitation went only to
the fixed address, a reply appeared by itself in 14 seconds, relabelling rewrote the waiting answer, and the call was
booked after the answer was approved. Light, dark and 390 px. Automated: `tests/test_results.py`, on SQLite and Postgres.

Not verified: a real email or a real calendar invitation, because none was sent as a test.

Added the same day: the disagreement score also shows how far your version is from the agent's draft, every contact is
marked "Demo only" while the fixed address is on, and four proofs sit under the boxes (right websites, scoring against your
own judgement, what the gate stopped, and AI cost for each meeting). All are counted from records and start at zero.
Checked in the browser on a copy of the data: one judgement of each kind, an invalid address stopped and counted once, and
an edited email compared word by word.

## 10. Ten websites, the best three get an email (23 Dec 2026)

Ten real websites were run on an empty test copy without Hunter or Groq keys. All ten were read and scored in 9 seconds.
Only the best three got a prospect and a draft. The three emails were sent through a stand-in Google and all three were
addressed to info@dayoneconsulting.in, and a reply to one of them was matched to its company. Automated:
`tests/test_top_three.py`, on SQLite and Postgres.

When Hunter finds nobody, is not connected or has no searches left, the email greets the team ("Hi Attio team") while every
email goes to the fixed address. No name is guessed. That contact is never written to HubSpot.

Not verified: a live Hunter search for these companies (it would use the monthly searches), and a real email.
