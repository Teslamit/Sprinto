/* Live results: one section on the Overview with every step from company to booked call, updating by itself.
   Each box redraws only when its own content changed, so reading, scrolling and editing are never interrupted. */
"use strict";

const LV_TONE = { interested: "green", more_info: "blue", hesitant: "amber", not_interested: "off" };
const LV_TIME = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const LV_DAY = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short" });
const lvTime = (iso) => { const d = new Date(iso), day = LV_DAY.format(d); return `<time datetime="${esc(iso)}" title="${esc(fmtIST(iso))}">${day === LV_DAY.format(new Date()) ? "" : `<i>${day}</i>`}${LV_TIME.format(d)}</time>`; };
const lvWait = (s) => s == null ? "None yet" : s < 60 ? `${s < 10 && s % 1 ? s.toFixed(1) : Math.round(s)} s` : s < 5400 ? `${+(s / 60).toFixed(1)} min` : s < 172800 ? `${+(s / 3600).toFixed(1)} h` : `${Math.round(s / 86400)} days`;
const lvChip = (g, names) => g ? `<span class="lv-chip ${LV_TONE[g]}">${esc(names[g])}</span>` : "";
const lvBox = (key, n, title, cls = "") => `<section class="lv-box ${cls}" id="lv-${key}" aria-labelledby="lv-${key}-h" tabindex="-1"><header>${typeof n === "string" ? pic(n) : `<span class="lv-n" aria-hidden="true">${n}</span>`}<h3 id="lv-${key}-h">${title}</h3><div class="lv-x" data-x="${key}"></div></header><div class="lv-b" data-b="${key}">${'<div class="skeleton sk-line"></div>'.repeat(3)}</div></section>`;

const lv = { el: null, d: null, was: {}, company: null, draft: null, full: null, edit: false, open: new Set(), seen: null, asked: 0, timer: null, score: "edits" };
const lvMoney = (v) => v > 0 && v < .01 ? "under ₹0.01" : `₹${v.toLocaleString("en-IN", { minimumFractionDigits: v && v < 100 ? 2 : 0, maximumFractionDigits: v < 100 ? 2 : 0 })}`;

function mountLive(slot) {
  if (!slot) return;
  if (!lv.el) {
    lv.el = document.createElement("section");
    lv.el.className = "lv"; lv.el.id = "live-results"; lv.el.setAttribute("aria-label", "Live results");
    lv.el.innerHTML = `<header class="lv-head"><div><h2>Sprinto outreach agent - live results</h2><p data-b="who"></p></div><div class="lv-side"><a class="link" href="/how" target="_blank" rel="noopener">How it works</a><span class="lv-live" data-b="pulse" role="status"></span></div></header>
      <div class="lv-steps">${[["fits", "ICP-fit companies"], ["review", "Review and send"], ["talks", "Live conversations and results"]].map(([k, l], i) => `<button type="button" data-step="${k}"><span class="lv-n">${i + 1}</span><b>${l}</b><em data-b="step-${k}"></em></button>`).join("")}</div>
      <div class="lv-r lv-ra">${lvBox("fits", 1, "ICP-fit companies <small>(minimum 3)</small>")}${lvBox("review", 2, "Review and send")}</div>
      <div class="lv-r">${lvBox("counters", 3, "Counters")}</div>
      <div class="lv-r lv-rc">${lvBox("talks", 4, "Conversations")}${lvBox("chain", 4, "Full email chain")}${lvBox("reading", 5, "Agent's reading of the last reply")}</div>
      <div class="lv-r lv-rd">${lvBox("log", 6, "Action log")}${lvBox("meetings", 7, "Meetings")}${lvBox("score", 8, "Disagreement score")}</div>
      <div class="lv-sub"><h3>Proof</h3><p>Counted from real records, nothing made up. It grows as you use Sprinto.</p></div>
      <div class="lv-r lv-re">${lvBox("p-website", "globe", "Scraper accuracy", "lv-p")}${lvBox("p-fit", "target", "Scoring alignment", "lv-p")}${lvBox("p-guards", "shield", "Feature guardrails", "lv-p")}${lvBox("p-cost", "db", "Loop and cost control", "lv-p")}</div>`;
    lv.el.addEventListener("click", lvClick);
    lv.el.addEventListener("input", lvInput);
    lv.el.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.matches("[data-point]")) { e.preventDefault(); e.target.dispatchEvent(new MouseEvent("click", { bubbles: true })); } });
  }
  slot.replaceWith(lv.el);
  // state.live is only empty when you arrive from another page. A refresh of this page keeps the open editor and the cursor
  if (lv.edit && !state.dirty && !state.live) { lv.edit = false; lvReview(true); }
  else if (lv.edit && document.activeElement === document.body) $("#lv-e", lv.el)?.focus({ preventScroll: true });
  clearInterval(lv.timer);
  lv.timer = setInterval(() => { if (!lv.el.isConnected) return clearInterval(lv.timer); if (document.visibilityState === "visible") lvLoad(); }, 3000);
  return lvLoad();
}

let lvLoading = null;
const lvLoad = () => lvLoading || (lvLoading = lvFetch().finally(() => { lvLoading = null; }));
async function lvFetch() {
  const want = lv.company;
  try { lv.d = await api("GET", `/api/results${want ? `?company=${want}` : ""}`); lv.off = false; }
  catch (e) { lv.off = true; lvPut("pulse", "<i></i>Connection lost, trying again"); $("[data-b=pulse]", lv.el).classList.add("bad"); if (!lv.d) for (const k of ["fits", "review", "counters", "talks", "chain", "reading", "log", "meetings", "score", "p-website", "p-fit", "p-guards", "p-cost"]) lvPut(k, `<p class="lv-none">${esc(e.message)}</p>`); return; }
  if (want !== lv.company) return lvFetch(); // another conversation was opened while this answer was on its way
  lvDraw();
  await lvDraft();
  if (lv.d.disagreement.missing && lv.asked < 20) { lv.asked++; api("POST", "/api/results/second-read").then(() => lvLoad()).catch(() => {}); }
}

// put new content in a box only when it differs, and keep the place you had scrolled to
function lvPut(key, html, where = "b") {
  const id = `${where}:${key}`; if (lv.was[id] === html) return false;
  const el = $(`[data-${where}="${key}"]`, lv.el); if (!el) return false;
  const first = lv.was[id] === undefined, old = $(".lv-scroll", el)?.scrollTop, focus = el.contains(document.activeElement) ? document.activeElement.dataset.f : null;
  lv.was[id] = html; el.innerHTML = html;
  const now = $(".lv-scroll", el); if (now && old) now.scrollTop = old;
  if (focus) $(`[data-f="${focus}"]`, el)?.focus({ preventScroll: true });
  if (!first && now) $$(".lv-scroll", el).forEach((x) => x.classList.add("again"));
  return true;
}
const lvNew = (id) => lv.seen && !lv.seen.has(id) ? " fresh" : "";

function lvDraw() {
  const d = lv.d, S = d.sender, c = d.counters, G = d.groups, paused = state.meta?.paused;
  $("[data-b=pulse]", lv.el).classList.toggle("bad", !!paused);
  lvPut("pulse", paused ? "<i></i>The agent is paused" : "<i></i>Live - updates without refresh");
  lvPut("who", `${esc(S.name)}<span>sending as ${S.address ? `<b>${esc(S.address)}</b>` : `<b>practice mode</b> <a class="link" href="#/integrations">Connect Gmail</a>`}</span>${S.to ? `<span>all emails go to ${esc(S.to)}</span>` : ""}`);
  lvPut("step-fits", d.fits_total ? `${d.fits_total} found` : ""); lvPut("step-review", d.queue.length ? `${d.queue.length} waiting` : ""); lvPut("step-talks", d.conversations.length ? `${d.conversations.length} open` : "");

  // 1: companies that passed, with the pages that show why
  const TAG = { invalid: ["Does not work", "red"], verified: ["Verified", "green"], confirmed: ["Confirmed by you", "green"], unverified: ["Not verified", "off"] };
  const short = Math.max(0, 3 - d.fits_total);
  lvPut("fits", d.fits.length ? `<table class="lv-t"><thead><tr><th>Company</th><th>Why it fits (with sources)</th><th>Contact</th><th>Designation</th><th>Email ID</th></tr></thead><tbody>${d.fits.slice(0, 5).map((f) => `<tr data-row="${f.id}" data-draft="${f.draft_id || ""}" class="${f.draft_id || f.talked ? "can" : ""}${lv.full?.company?.id === f.id ? " on" : ""}">
      <td data-l="Company"><a href="#/company/${f.id}"><b>${esc(f.name)}</b></a>${f.outside ? '<small class="lv-dim">Fits, but outside the top 3</small>' : f.pending ? '<small class="lv-dim">Others are still being scored</small>' : ""}</td>
      <td data-l="Why it fits">${esc(f.why)}. ${f.sources.map((s) => `<a class="lv-src" href="${f.demo ? `#/company/${f.id}` : esc(s.url)}"${f.demo ? "" : ' target="_blank" rel="noopener"'} title="${esc(s.quote ? `“${s.quote}”` : s.url)}">${esc(s.name)}</a>`).join(", ")}</td>
      <td data-l="Contact">${f.contact ? `${esc(f.contact)}${f.points ? `<small class="lv-dim" title="${esc(f.points.why)}">${f.points.total} of 100 points</small>` : ""}` : f.outside ? `<button type="button" class="btn k3 sm" data-find="${f.id}" data-f="find${f.id}" title="Looks up a person with Hunter, then writes an email for you to check">Find email</button>` : `<span class="lv-dim">${f.pending ? "Waiting for the top 3" : f.looking ? "Looking now" : "Nobody found"}</span>`}</td><td data-l="Designation">${esc(f.title || "")}</td>
      <td data-l="Email ID">${f.email ? `<span class="lv-mail">${esc(f.email).replace(/[@.]/g, "<wbr>$&")}</span> ${S.to || f.demo ? `<span class="lv-tag amber" title="${f.email === S.to ? "Nobody was found by name, so the email greets the team" : "Shown for the demo. No email ever goes to this person"}">Demo only</span>` : ""}${f.demo || f.email === S.to ? "" : ` <span class="lv-tag ${TAG[f.address][1]}">${TAG[f.address][0]}</span>`}` : ""}</td></tr>`).join("")}</tbody></table>
      ${short ? `<p class="lv-note warn">${plural(short, "more company", "more companies")} needed to reach three. <a class="link" href="#/discovery">Find companies</a></p>` : d.fits_total > 5 ? `<p class="lv-note"><a class="link" href="#/pipeline?sort=score">See all ${d.fits_total} companies that fit</a></p>` : ""}`
    : `<div class="lv-empty"><p>No company has passed your rules yet.</p><a class="btn k3 primary" href="#/discovery">Find companies</a></div>`);

  // 3: the four numbers
  const t = c.reply_time, tile = (href, v, label, note = "") => `<a href="${href}"><b>${v}</b><span>${label}</span>${note ? `<small>${note}</small>` : ""}</a>`;
  lvPut("counters", `<div class="lv-tiles">${tile("#/inbox?f=all", `<span data-cnt="lv-sent">${c.sent}</span>`, "Emails sent", c.practice_sent ? `${c.practice_sent === c.sent ? "all" : c.practice_sent} in practice mode` : "")}${tile("#/inbox?f=all", `<span data-cnt="lv-rep">${c.replies}</span>`, "Replies received")}${tile("#/meetings", `<span data-cnt="lv-meet">${c.meetings}</span>`, "Meetings booked")}${tile("#/activity", lvWait(t.seconds), "Average agent reply time", t.answers ? `from reply to written answer, over ${plural(t.answers, "answer")}` : "starts with the first answer")}</div>`);

  // 4: who is talking, and the whole conversation
  const at = d.chosen?.id;
  lvPut("talks", d.conversations.length ? `<div class="lv-scroll lv-list">${d.conversations.map((x) => `<button type="button" data-talk="${x.id}" data-f="t${x.id}" aria-pressed="${x.id === at}" class="${x.id === at ? "on" : ""}"><span><b>${esc(x.name)}</b><small>${x.contact ? `${esc(x.contact)}, ` : ""}${plural(x.n, "email")}</small></span>${x.group ? lvChip(x.group, G) : `<span class="lv-chip none">${x.replied ? "Reading now" : "No reply yet"}</span>`}</button>`).join("")}</div><p class="lv-note">New replies appear on their own</p>`
    : '<div class="lv-empty"><p>Conversations start with your first email.</p></div>');
  $("#lv-chain-h", lv.el).textContent = `Full email chain${d.chosen ? ` - ${d.chosen.name}` : ""}`;
  const R = d.reading, words = R && !R.waiting ? R.words : null, answer = d.queue.find((q) => q.company_id === at && q.kind !== "initial");
  const mark = (m) => { const i = words && m.id === R.message_id ? m.body.indexOf(words) : -1; return i < 0 ? esc(m.body) : `${esc(m.body.slice(0, i))}<mark>${esc(words)}</mark>${esc(m.body.slice(i + words.length))}`; };
  lvPut("chain", d.chain.length ? `<div class="lv-scroll lv-chain">${d.chain.map((m) => { const long = m.body.length > 330 || m.body.split("\n").length > 7, open = !long || lv.open.has(m.id) || (words && m.id === R.message_id);
      return `<article class="${m.direction}${lvNew(`m${m.id}`)}"><header><span>${m.direction === "out" ? "Agent to prospect" : "Prospect to agent"}${m.practice ? ' <em class="lv-tag off">Practice</em>' : ""}</span>${lvTime(m.created_at)}</header><div class="lv-text${open ? "" : " cut"}">${mark(m)}</div>${long && !(words && m.id === R.message_id) ? `<button type="button" class="lv-more" data-more="${m.id}" data-f="e${m.id}" aria-expanded="${open}">${open ? "Show less" : "Show all"}</button>` : ""}</article>`; }).join("")}</div>
      <div class="lv-foot">${answer ? `<button type="button" class="btn k3 primary" data-check="${answer.id}" data-f="chk">Check the waiting answer</button>` : ""}${d.chosen && !d.chosen.opted_out && d.chain.every((m) => m.practice) ? `<button type="button" class="btn k3" data-practice data-f="prac">Add a practice reply</button>` : ""}</div>`
    : '<div class="lv-empty"><p>The emails and replies show here, oldest first.</p></div>');

  // 5: what the agent made of the last reply. Another label is one click, until the reply is answered
  lvPut("reading", !R ? `<div class="lv-empty"><p>${d.chosen ? `${esc(d.chosen.name)} has not replied yet. The reading appears here by itself.` : "Nobody has replied yet."}</p></div>` : R.waiting ? '<div class="lv-empty"><span class="spinner"></span><p>The agent is reading the reply now.</p></div>'
    : `<dl class="lv-dl"><dt>Label</dt><dd>${lvChip(R.group, G)}${R.exact !== G[R.group] ? `<small>${esc(R.exact)}</small>` : ""}</dd>
      <dt>Other labels</dt><dd class="lv-others">${Object.keys(G).filter((g) => g !== R.group).map((g) => `<button type="button" class="lv-chip ${LV_TONE[g]}" data-label="${g}" data-f="l${g}"${R.locked ? " disabled" : ""}>${esc(G[g])}</button>`).join("")}<small>${esc(R.locked || "Wrong label? Pick the right one")}</small></dd>
      <dt>Reason</dt><dd>${esc(R.reason)}${R.doubt ? `<small class="warn">Not certain: ${esc(R.doubt)}</small>` : ""}</dd>
      <dt>Exact words that decided it</dt><dd>${R.words ? `<blockquote>“${esc(R.words)}”</blockquote>` : '<span class="lv-dim">No single phrase decided it</span>'}</dd>
      ${R.second ? `<dt>Second reading</dt><dd>${lvChip(R.second, G)}<small>${Math.round(R.score * 100)} of 100 apart</small></dd>` : ""}</dl>`);

  // 6, 7
  lvPut("log", d.log.length ? `<ol class="lv-scroll lv-log">${d.log.map((x) => `<li class="${lvNew(`${x.at}${x.text}`).trim()}">${lvTime(x.at)}<span>${x.strong ? `<b>${esc(x.strong)}</b> ` : ""}${esc(x.text)}${x.practice ? ' <em class="lv-tag off">Practice</em>' : ""}</span></li>`).join("")}</ol>` : '<div class="lv-empty"><p>Every step the agent takes is listed here.</p></div>');
  const INV = { sent: ["Sent", "green", "The calendar invitation went out"], practice: ["Practice", "off", "Booked on the practice calendar. Nobody was invited"], held: ["After you send", "amber", "The time is held. The invitation goes out when you send the answer"], not_sent: ["Not sent", "red", "The call is on your calendar, but no invitation went out"] };
  lvPut("meetings", `${d.meetings.length ? `<div class="lv-scroll"><table class="lv-t lv-tm"><thead><tr><th>Company</th><th>Time (IST)</th><th>Invite</th></tr></thead><tbody>${d.meetings.map((m) => `<tr><td><a href="#/company/${m.company_id}"><b>${esc(m.company)}</b></a>${m.contact ? `<small>${esc(m.contact)}</small>` : ""}</td><td><a class="lv-when" href="#/meetings">${esc(fmtIST(m.start_utc).replace(" IST", "").replace(/ (\d\d:\d\d)$/, ", $1"))}</a></td><td><span class="lv-chip ${INV[m.invite][1]}" title="${INV[m.invite][2]}">${INV[m.invite][0]}</span></td></tr>`).join("")}</tbody></table></div>` : '<div class="lv-empty"><p>Booked calls appear here.</p><a class="btn k3" href="#/meetings">Open the calendar</a></div>'}<p class="lv-note">Shows who, what time, and whether the invite went out</p>`);

  // 8: your version against the draft, and one reader against the other. One chart at a time, both numbers always in view
  const D = d.disagreement, E = d.edits, over = D.points.filter((p) => p.score >= D.line), and = (a) => a.length > 1 ? `${a.slice(0, -1).join(", ")} and ${a.at(-1)}` : a[0];
  const of100 = (v) => Math.round(v * 100), reads = D.points.map((p) => ({ ...p, score: of100(p.score) })), line = of100(D.line);
  const tab = (k, v, l) => `<button type="button" role="tab" data-score="${k}" data-f="s${k}" aria-selected="${lv.score === k}"><span>${l}</span><b>${v == null ? "None yet" : `${v}<i>of 100</i>`}</b></button>`;
  const CHANGED = (n) => n === 0 ? "Sent as written" : n <= 20 ? "Small edits" : n <= 60 ? "Changed a lot" : "Mostly rewritten", APART = (n) => n < 10 ? "Same reading" : n < line ? "Close" : "Read this one yourself";
  const mine = E.points.map((p) => ({ ...p, email: p.draft_id, word: CHANGED(p.score), say: `Email ${p.n}, ${p.company}: ${p.score} of 100. ${CHANGED(p.score)}. Click to compare` }));
  const theirs = reads.map((p) => ({ ...p, word: APART(p.score), say: `Reply ${p.n}, ${p.company}: ${p.score} of 100 apart. Agent: ${p.first}. Second reading: ${p.second}` }));
  lvPut("score", `<div class="lv-two" role="tablist" aria-label="Disagreement score">${tab("edits", E.emails ? E.average : null, "Agent's draft and your version")}${tab("reads", D.replies ? of100(D.average) : null, "Two readings of a reply")}</div>${lv.score === "edits"
    ? E.emails ? `${lvScores(mine, { label: "Email number" })}<p class="lv-note">How much you changed the draft before sending. ${E.span > 2 && E.first !== E.last ? `Your first ${E.span} emails averaged <b>${E.first}</b>, your latest ${E.span} <b>${E.last}</b>. ` : ""}Click an email to see the change.</p>`
      : '<div class="lv-empty"><p>Edit and send an email. This then shows how far your version is from the draft.</p></div>'
    : D.replies ? `${lvScores(theirs, { line, label: "Reply number" })}<p class="lv-note">Every reply is read twice. This is how far apart the two readings are. ${over.length ? `<b>${over.length === 1 ? `Reply ${over[0].n} is the one` : `Replies ${and(over.map((p) => p.n))} are the ones`} to review.</b>` : "No reply needs a second look."}${D.points.at(-1).by === "word check" ? " The second reading is a word check until Groq is connected." : ""}</p>`
      : `<div class="lv-empty"><p>${D.missing ? "The second model is reading your replies now." : "Each reply is read twice. This shows how far the two readings are apart."}</p></div>`}`);

  // the four proofs
  const P = d.evidence, g = P.guards, m = P.cost;
  const judged = (k, right, start, none) => { const s = P[k], need = P.target - s.answered;
    return `${s.answered ? `<p class="lv-big"><b>${s.agreed} of ${s.answered}</b></p><span class="lv-bar" role="img" aria-label="${s.agreed} of ${s.answered}"><i style="width:${Math.round(100 * s.agreed / s.answered)}%"></i></span>` : `<p class="lv-big"><b class="lv-zero">${s.left ? "Not checked yet" : "Nothing to check yet"}</b></p>`}
      <p class="lv-say">${s.answered ? right : s.left ? start : none}${need > 0 && s.answered ? s.left ? ` Check ${need} more to reach ${P.target}.` : " You have checked them all." : ""}</p>
      <div class="lv-foot">${s.left ? `<button type="button" class="btn k3${need > 0 ? " primary" : ""}" data-judge="${k}" data-f="j${k}">${s.answered ? "Check the next one" : "Check the first one"}</button>` : `<a class="btn k3${need > 0 ? " primary" : ""}" href="#/discovery">Find companies</a>`}</div>`; };
  lvPut("p-website", judged("website", "were read correctly, by your own check.", `Compare ${P.target} websites with what the agent wrote down about them.`, "Paste 10 websites first. Then compare each one with what the agent wrote down."));
  lvPut("p-fit", judged("fit", "got the same answer from you and the agent.", `You judge ${P.target} companies first. Then you see if the agent's score agrees.`, "Find or add companies first. Then judge them and see if the agent's score agrees."));
  lvPut("p-guards", `<div class="lv-pair"><p class="lv-big"><b>${g.stopped}</b>${g.stopped === 1 ? "email" : "emails"} stopped by the gate</p><p class="lv-big"><b>${g.booked}</b>${g.booked === 1 ? "meeting" : "meetings"} booked by the agent</p></div><p class="lv-say">${g.latest ? `${g.bad_address ? `${g.bad_address === 1 ? "One was" : `${g.bad_address} were`} for an email address that does not work. ` : ""}Last stop${g.latest.company ? `, ${esc(g.latest.company)}` : ""}: ${esc(g.latest.why)}.` : "Every email is checked when you press send: the address, the times offered and the facts. A bad one is stopped and counted here."}</p><div class="lv-foot"><a class="btn k3" href="#/learning?tab=proof">See every guard</a></div>`);
  lvPut("p-cost", `<div class="lv-pair"><p class="lv-big"><b>${E.span && E.first !== E.last ? `${E.first} to ${E.last}` : E.span ? E.last : E.emails ? E.average : "None yet"}</b>disagreement score</p><p class="lv-big"><b>${lvMoney(m.each ?? m.rupees)}</b>${m.each == null ? "of AI so far" : "of AI for each meeting"}</p></div><p class="lv-say">${E.span ? `Your ${E.span === 1 ? "first email against your latest" : `first ${E.span} emails against your latest ${E.span}`}${E.first === E.last ? ": no change yet" : ""}. ` : "The score needs two sent emails to show a change. "}${m.calls ? `Cost is ${plural(m.calls, "AI request")} at list price, ₹${m.rate} to the dollar.` : "The built-in rules did all the work so far, and they are free."}</p><div class="lv-foot"><a class="btn k3" href="#/learning?tab=scores">See what it learned</a></div>`);

  const ids = [...d.chain.map((m) => `m${m.id}`), ...d.log.map((x) => `${x.at}${x.text}`)];
  lv.seen = lv.seen && lv.at === at ? new Set([...lv.seen, ...ids]) : new Set(ids); lv.at = at;
}

// a line needs a few points to say anything, so the newest ones are always named bars and the line joins them from the third on
function lvScores(points, o) {
  const last = points.slice(points.length > 2 ? -2 : -3).reverse(), hot = (p) => o.line != null && p.score >= o.line;
  return `${points.length > 2 ? lvChart(points, { max: 100, ...o }) : ""}<div class="lv-meters">${last.map((p) => `<button type="button" data-point="${p.company_id}"${p.email ? ` data-email="${p.email}"` : ""} data-f="m${o.label[0]}${p.n}" title="${esc(p.say)}" class="${hot(p) ? "hot" : ""}">
    <span><b>${esc(p.company)}</b><small>${p.word}</small></span><em>${p.score}</em><i><u style="width:${p.score && Math.max(3, p.score)}%"></u></i></button>`).join("")}</div>${points.length > 2 ? "" : '<p class="lv-ends"><span>0 is the same</span><span>100 is all different</span></p>'}`;
}
function lvChart(points, { max, line = null, label }) {
  const W = 360, H = 138, L = 32, R = 10, T = 12, B = 34, x = (i) => points.length < 2 ? (L + W - R) / 2 : L + 10 + i * (W - L - R - 20) / (points.length - 1), y = (v) => T + (1 - v / max) * (H - T - B);
  const hot = (p) => line != null && p.score >= line, every = Math.ceil(points.length / 10), busy = points.some((p, i) => x(i) > W - 110 && p.score > line - 6 && p.score < line + 20); // keep the label clear of the points
  return `<svg class="lv-svg" viewBox="0 0 ${W} ${H}" role="group" aria-label="Disagreement score by ${label.toLowerCase()}">
    <path class="ax" d="M${L} ${T}V${H - B}H${W - R}"/><text x="${L - 6}" y="${T + 4}" text-anchor="end">${max}</text><text x="${L - 6}" y="${H - B + 4}" text-anchor="end">0</text>
    ${line == null ? "" : `<path class="rl" d="M${L} ${y(line)}H${W - R}"/><text class="rt" x="${busy ? L + 6 : W - R}" y="${y(line) - 6}" text-anchor="${busy ? "start" : "end"}">Review line ${line}</text>`}
    <polyline class="ln" points="${points.map((p, i) => `${x(i).toFixed(1)},${y(p.score).toFixed(1)}`).join(" ")}"/>
    ${points.map((p, i) => `<g class="pt${hot(p) ? " hot" : ""}" data-point="${p.company_id}"${p.email ? ` data-email="${p.email}"` : ""} tabindex="0" role="button" aria-label="${esc(p.say)}"><title>${esc(p.say)}</title><circle class="hit" cx="${x(i)}" cy="${y(p.score)}" r="13"/><circle class="dot" cx="${x(i)}" cy="${y(p.score)}" r="${hot(p) ? 5.5 : 4.2}"/></g>${i % every ? "" : `<text x="${x(i)}" y="${H - B + 15}" text-anchor="middle">${p.n}</text>`}`).join("")}
    <text x="${(L + W - R) / 2}" y="${H - 3}" text-anchor="middle">${label}</text></svg>`;
}
// what you changed in one email, word by word
async function lvYours(id) {
  try {
    const x = await api("GET", `/api/drafts/${id}`), same = x.subject === x.original_subject && x.body.trim() === x.original_body.trim();
    sidePanel({ title: esc(x.company.name), sub: same ? "You sent this one exactly as the agent wrote it" : "Your version against the agent's draft",
      body: `<div class="lv-dif">${same ? "" : '<p class="lv-key"><del>Taken out by you</del><ins>Added by you</ins></p>'}<dl class="lv-dl"><dt>Subject</dt><dd>${wordDiff(x.original_subject, x.subject)}</dd></dl><div class="lv-paper">${wordDiff(x.original_body, x.body)}</div></div>` });
  } catch (e) { toast(e.message, "error"); }
}
// you judge first, then see what the agent decided
const lvJudge = (k) => modal({ title: PV_ASK[k].h, desc: PV_ASK[k].p, ic: PV_ASK[k].ic, wide: true, confirm: "", cancel: "Done", body: `<div class="pv lv-quiz">${'<div class="skeleton sk-line"></div>'.repeat(3)}</div>`,
  onOpen: (ov) => pvQuiz($(".lv-quiz", ov), k, () => lvLoad()).catch((e) => { $(".modal-error", ov).textContent = e.message; }) });

// 2: the email that waits for you. The rest of the section keeps updating while you edit it
const lvQueue = () => (lv.d?.queue || []).filter((q) => !outbox.has(`d${q.id}`));
async function lvDraft(id) {
  if (lv.edit && id === undefined) return;
  const q = lvQueue(), at = q.find((x) => x.id === (id ?? lv.draft)) || q[Math.min(lv.place || 0, q.length - 1)];
  lv.draft = at?.id ?? null; lv.place = Math.max(0, q.indexOf(at)); // when this one is sent, the next one takes its place
  if (!at) { lv.full = null; return lvReview(); }
  if (lv.full?.id !== at.id || lv.stamp !== `${at.id}${at.status}${at.updated_at}`) {
    try { const full = await withFreshTimes(await api("GET", `/api/drafts/${at.id}`)); if (lv.draft !== at.id || (lv.edit && id === undefined)) return; lv.full = full; lv.stamp = `${at.id}${at.status}${at.updated_at}`; }
    catch (e) { if (e.status !== 404) toast(e.message, "error"); return; }
  }
  lvReview();
}
function lvReview(force) {
  const x = lv.full, q = lvQueue(), i = q.findIndex((r) => r.id === lv.draft), S = lv.d?.sender;
  if (!S) return;
  if (force) delete lv.was["b:review"];
  lvPut("review", q.length > 1 ? `<button type="button" class="lv-step" data-go="-1" data-f="prev" aria-label="Previous email"${i <= 0 ? " disabled" : ""}>${icon("chevron", "sm")}</button><span>${i + 1} of ${q.length}</span><button type="button" class="lv-step next" data-go="1" data-f="next" aria-label="Next email"${i >= q.length - 1 ? " disabled" : ""}>${icon("chevron", "sm")}</button>` : "", "x");
  if (!x) return void lvPut("review", '<div class="lv-empty"><p>No email is waiting for you. The next one appears here as soon as it is written.</p></div>');
  const name = x.company.name, ct = x.contact || {}, k = x.subject.toLowerCase().indexOf(name.toLowerCase()), subject = k < 0 ? esc(x.subject) : `${esc(x.subject.slice(0, k))}<b>${esc(x.subject.slice(k, k + name.length))}</b>${esc(x.subject.slice(k + name.length))}`;
  $$("[data-row]", lv.el).forEach((r) => r.classList.toggle("on", +r.dataset.row === x.company.id));
  lvPut("review", `<dl class="lv-mailto"><dt>To${S.to ? " (hard-coded)" : ""}</dt><dd>${esc(S.to || ct.email || "No address yet")}${S.to ? icon("lock", "sm") : ""}</dd>
      <dt>${lv.edit ? '<label for="lv-s">Subject (company name included)</label>' : "Subject (company name included)"}</dt><dd>${lv.edit ? `<input id="lv-s" class="input" maxlength="200" value="${esc(x.subject)}">` : `<span>${subject}</span>`}</dd></dl>
      ${lv.edit ? `<textarea id="lv-e" class="textarea" rows="10" aria-label="Email text">${esc(x.body)}</textarea>` : `<div class="lv-paper lv-scroll" tabindex="0" aria-label="Email text">${newTimes === x.id ? esc(x.body).replace(/^•.*IST.*$/gm, (t) => `<mark class="lv-new">${t}</mark>`) : esc(x.body)}</div>`}
      ${lv.edit ? "" : checkList(x.checks)}
      <div class="lv-foot">${lv.edit ? '<button type="button" class="btn k3" data-cancel>Cancel</button><button type="button" class="btn k3" data-save>Save</button>' : '<button type="button" class="btn k3" data-edit data-f="edit">Edit</button>'}<button type="button" class="btn k3 primary" data-send data-f="send">Approve and send</button></div>
      <p class="lv-note">Nothing is sent until a person clicks Approve and send. ${ct.name ? `Written for ${esc(ct.name)}${ct.title ? `, ${esc(ct.title)}` : ""}. ` : ""}${S.live ? "" : "In practice mode it is only recorded."}</p>`);
}
function lvInput() {
  const s = $("#lv-s", lv.el), b = $("#lv-e", lv.el); if (!s || !lv.full) return;
  state.dirty = s.value !== lv.full.subject || b.value !== lv.full.body; state.dirtySay = "You changed this email and have not saved it. Leaving discards your edits.";
}
const lvText = () => lv.edit ? { subject: $("#lv-s", lv.el).value, body: $("#lv-e", lv.el).value } : { subject: lv.full.subject, body: lv.full.body };
async function lvSave() {
  if (lv.edit && state.dirty) await api("PUT", `/api/drafts/${lv.full.id}`, lvText());
  state.dirty = false; state.dirtySay = ""; lv.edit = false; lv.stamp = null; await lvLoad(); await lvDraft(lv.draft);
}
async function lvLeaveEdit() {
  if (lv.edit && state.dirty && !(await ask("Leave without saving?", "You changed this email and have not saved it.", "Discard changes"))) return false;
  lv.edit = false; state.dirty = false; state.dirtySay = ""; lvReview(true); return true;
}
async function lvSend() {
  if (lv.edit) await lvSave();
  const x = lv.full; if (!x) return;
  const gap = x.body.match(/\[(add|answer|todo|fill)[^\]]*\]?/i), stop = firstStop(x.checks);
  if (gap) { lv.edit = true; lvReview(true); const b = $("#lv-e", lv.el); b.focus(); b.setSelectionRange(gap.index, gap.index + gap[0].length); throw new Error("Fill in the part in square brackets first. It is selected for you."); }
  if (stop) {
    if (await handleStop(x, stop, async () => { lv.stamp = null; await lvLoad(); await lvDraft(x.id); })) return $("#lv-review .lv-new", lv.el)?.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
    lvLoad(); throw new Error(`${stop.title}. Fix it, then send.`); }
  const who = lv.d.sender.to ? `${lv.d.sender.to} for ${x.company.name}` : x.contact?.name ? `${x.contact.name}, ${x.company.name}` : x.company.name, key = `d${x.id}`;
  scheduleSend({ key, who, run: () => x.status === "approved" ? api("POST", `/api/drafts/${x.id}/send`) : api("POST", `/api/drafts/${x.id}/approve`, { subject: x.subject, body: x.body, send: true }),
    onSent: (res) => { toast(res.delivery === "simulated" ? `Recorded for ${x.company.name}. Practice mode: no email left Sprinto` : `Sent for ${x.company.name}${lv.d.sender.to ? ` to ${lv.d.sender.to}` : ""}`); lv.company = x.company.id; return lvLoad(); },
    onUndo: () => { lv.draft = x.id; lv.stamp = null; lvLoad(); } });
  lv.draft = null; await lvDraft();
}

async function lvClick(e) {
  const hit = (sel) => e.target.closest(sel), b = hit("button, [data-point], tr[data-row]"); if (!b || hit("a")) return;
  const s = b.dataset;
  const show = (id) => { lv.company = id; return lvLoad().then(() => lv.d?.chosen?.id === id || lvLoad()); };
  if (s.step) { const box = $(`#lv-${s.step}`, lv.el); box.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" }); return box.focus({ preventScroll: true }); }
  if (s.find) return withBusy(b, async () => { await api("POST", `/api/companies/${s.find}/resume`, { stage: "contacts" }); toast("Looking for a person. The email appears in Review and send"); pump(); lv.stamp = null; await lvLoad(); });
  if (s.talk) return show(+s.talk);
  if (s.point && s.email) return lvYours(+s.email);
  if (s.point) { await show(+s.point); return $("#lv-reading", lv.el).scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" }); }
  if (s.more) { const id = +s.more; lv.open.has(id) ? lv.open.delete(id) : lv.open.add(id); return lvDraw(); }
  if (s.row) { if (s.draft && +s.draft !== lv.draft && (await lvLeaveEdit())) await lvDraft(+s.draft); if (lv.d.conversations.some((t) => t.id === +s.row)) await show(+s.row); return; }
  if (s.go) { const q = lvQueue(), n = q[q.findIndex((r) => r.id === lv.draft) + +s.go]; if (n && (await lvLeaveEdit())) await lvDraft(n.id); return; }
  if (s.check) { if (await lvLeaveEdit()) { await lvDraft(+s.check); const box = $("#lv-review", lv.el); box.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" }); box.focus({ preventScroll: true }); } return; }
  if ("edit" in s) { lv.edit = true; lvReview(true); return $("#lv-e", lv.el).focus(); }
  if ("cancel" in s) return lvLeaveEdit();
  if ("save" in s) return withBusy(b, async () => { await lvSave(); toast("Saved. Read it once more, then send"); });
  if ("send" in s) return withBusy(b, lvSend);
  if (s.fix !== undefined) return withBusy(b, () => runFix(lv.full, lv.full.checks[+s.fix], { after: async () => { lv.stamp = null; await lvLoad(); } }));
  if (s.score) { lv.score = s.score; return lvDraw(); }
  if (s.judge) return lvJudge(s.judge);
  if ("practice" in s) return simulateReplyModal({ id: lv.d.chosen.id, name: lv.d.chosen.name }, lvLoad);
  if (s.label) { const G = lv.d.groups, R = lv.d.reading;
    return modal({ title: `Change the label to ${G[s.label]}?`, ic: "reply", confirm: "Change the label", desc: s.label === "not_interested" ? "The agent closes this conversation and writes no answer." : "The waiting answer is taken back and a new one is written for you to check. Nothing is sent.",
      onConfirm: async () => { await api("POST", `/api/messages/${R.message_id}/label`, { label: lv.d.set_to[s.label] }); toast(`Label changed to ${G[s.label]}`); setTimeout(lvLoad, 400); } }); }
}
