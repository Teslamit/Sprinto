/* What the agent is doing now, how good it is, and what went wrong: the live view in Agent activity, the scores, proof
   and reply tests in Learning, the problem cards, and what happened to each company in a search. */
"use strict";

// ------------------------------------------------------------------ paused, or writing to the test inbox: said on every page
const agentBanner = () => {
  const m = state.meta || {};
  if (m.paused) return `<div class="pv-ban stop" role="status">${pic("stop")}<div><b>The agent is paused</b><p>Nothing new starts and nothing is sent. Everything waits where it was.</p></div><button type="button" class="btn k3 primary" data-resume>${icon("play", "sm")}Switch it back on</button></div>`;
  if (m.sends_to) return /^#\/(approvals|inbox)/.test(location.hash) ? `<div class="pv-ban" role="status">${pic("mailcheck")}<div><b>Every email goes to ${esc(m.sends_to)}</b><p>This address is fixed, so no email ever reaches the real person.</p></div></div>` : "";
  if (m.test_inbox) return `<div class="pv-ban" role="status">${pic("mailcheck")}<div><b>Test inbox is on</b><p>Every email goes to ${esc(m.test_inbox)}, not to the real person.</p></div><a class="btn k3" href="#/settings?tab=approvals">Change this</a></div>`;
  return "";
};
async function setPaused(paused) {
  await api("POST", "/api/controls/pause", { paused }); await refreshMeta();
  toast(paused ? "The agent is paused. Nothing new starts or goes out" : "The agent is working again");
}
document.addEventListener("click", (e) => { const b = e.target.closest?.("[data-resume]"); if (b) withBusy(b, async () => { await setPaused(false); route(); }); });

// ------------------------------------------------------------------ problems with a service, once each, with what to do
const problemCards = (list) => (list || []).map((p) => `<article class="ig-e">${pic("alert", "bad")}<div class="ig-eb"><h3>${esc(p.broke)}</h3><p>${esc(p.advice)}</p>
    <ul class="pv-facts"><li>${icon("refresh", "sm")}Happened ${p.count === 1 ? "once" : `${p.count} times`}, last ${relTime(p.last_seen)}</li>${p.steps.length ? `<li>${icon("activity", "sm")}Affects: ${esc(p.steps.join(", "))}</li>` : ""}<li>${icon("clock", "sm")}${esc(p.effect)}</li></ul>
    <button type="button" class="btn k3" data-try-now="${p.id}">${icon("refresh", "sm")}Try now</button>${p.retry_at ? `<span class="pv-next">Sprinto also tries again by itself ${relTime(p.retry_at)}</span>` : ""}</div></article>`).join("");
const wireProblems = (root, after) => $$("[data-try-now]", root).forEach((b) => b.onclick = () => withBusy(b, async () => {
  const r = await api("POST", `/api/problems/${b.dataset.tryNow}/try-now`);
  toast(r.resumed ? `Trying again. ${plural(r.resumed, "step")} started` : "It is tried again the next time it is needed"); await refreshMeta(); await after?.(); }));

// ------------------------------------------------------------------ one search: what happened to every company it read about
const FATE = [["new", "New", "available", "Added and checked"], ["on_hold", "On hold", "clock", "Needs something from you first"], ["known", "Already known", "store", "Not added twice"], ["rejected", "Turned down", "stop", "Left out, with the reason"]];
async function searchReport(runId) {
  const r = await api("GET", `/api/discovery/find/${runId}/report`), all = FATE.reduce((a, [k]) => a + r.counts[k], 0);
  sidePanel({ title: "What happened to every company", sub: `${relTime(r.at)}${r.weeks ? `, looked back ${plural(r.weeks, "week")}` : ""}`,
    body: all ? `<div class="pv-rep">${FATE.filter(([k]) => r.counts[k]).map(([k, l, ic, say]) => `<section><header>${pic(ic)}<div><h3>${l}</h3><p>${say}</p></div><b>${r.counts[k]}</b></header>
        <ul>${r.groups[k].map((x) => `<li><div>${x.company_id ? `<a href="#/company/${x.company_id}">${esc(x.name)}</a>` : `<b>${esc(x.name || "No name found")}</b>`}<span>${esc(x.reason || "Being checked")}</span></div>${x.link ? `<a class="link" href="${esc(x.link)}" target="_blank" rel="noopener" title="${esc(x.headline || "")}">Article ${icon("external", "sm")}</a>` : ""}</li>`).join("")}</ul></section>`).join("")}</div>`
      : empty({ ic: "search", title: "No list for this search", text: "Sprinto started keeping this list later. Your next search has it." }) });
}

// ------------------------------------------------------------------ Agent activity: live now
const pvNum = (n, label, ic, href) => `<li><a href="${href}">${pic(ic)}<span><b>${n}</b>${label}</span></a></li>`;
async function liveNow(box) {
  let was = "";
  const draw = async () => {
    const d = await api("GET", "/api/live"), key = JSON.stringify(d); if (key === was || !box.isConnected) return; was = key;
    const c = d.counters, busy = c.working > 0, L = d.last_reply, mins = d.reply_time.minutes, wait = mins == null ? "" : mins < 1 ? "under a minute" : mins < 90 ? plural(mins, "minute") : mins < 2880 ? plural(Math.round(mins / 60), "hour") : plural(Math.round(mins / 1440), "day");
    box.innerHTML = `<div class="st pv"><section class="st-card"><header>${pic(d.paused ? "stop" : busy ? "refresh" : "tick", "", { spin: busy && !d.paused })}<div><h2>${d.paused ? "Paused" : busy ? "Working now" : "Ready, nothing to do"}</h2><p>${d.paused ? "Nothing new starts and nothing is sent." : busy ? `${plural(c.working, "step")} in progress or waiting for a turn.` : "The agent starts as soon as there is a company or a reply."}</p></div>
          <button type="button" class="lr-sw" role="switch" aria-checked="${!d.paused}" id="pv-on" aria-label="Agent working"><span>${d.paused ? "Off" : "On"}</span><i></i></button></header>
        <ul class="pv-nums">${pvNum(c.fit, "good fits", "target", "#/pipeline")}${pvNum(c.waiting, "waiting for you", "mailalert", "#/approvals")}${pvNum(c.sent, "emails sent", "send", "#/inbox?f=all")}${pvNum(c.replies, "replies", "reply", "#/inbox?f=all")}${pvNum(c.calls, "calls booked", "calendar", "#/meetings")}</ul>
        ${wait ? `<p class="pv-say">${icon("clock", "sm")}A reply usually gets its answer in ${wait}. Counted from ${plural(d.reply_time.answered, "answered reply")}.</p>` : ""}</section>
      <div class="st-two"><section class="st-card"><header>${pic("reply")}<div><h2>Latest reply</h2><p>${L ? `${esc(L.company)}, ${relTime(L.created_at)}` : "Nobody has replied yet"}</p></div></header>
          ${L ? `<div class="lr-paper pv-q"><div class="lr-body">${esc(L.body)}</div></div><ul class="pv-facts">${pvRead(L)}</ul><a class="btn k3" href="#/inbox?f=all&c=${L.company_id}">Open the conversation${icon("arrow")}</a>` : '<p class="pv-say">Replies show up here with what the agent made of them.</p>'}</section>
        <section class="st-card"><header>${pic("pen")}<div><h2>Next email for you to check</h2><p>${d.draft ? `${esc(KIND_LABEL[d.draft.kind] || "Email")} to ${esc(d.draft.company)}` : "Nothing is waiting"}</p></div></header>
          ${d.draft ? `<div class="lr-paper pv-q"><div class="lr-sub"><small>Subject</small><b>${esc(d.draft.subject)}</b></div><div class="lr-body">${esc(d.draft.body)}</div></div><a class="btn k3 primary" href="#/approvals?draft=${d.draft.id}">Read and decide${icon("arrow")}</a>` : '<p class="pv-say">New emails appear here as soon as they are written.</p>'}</section></div>
      <div class="st-two"><section class="st-card"><header>${pic("target")}<div><h2>Newest good fits</h2><p>With the line on their website that supports it.</p></div></header>
          ${d.fits.length ? `<ul class="pv-list">${d.fits.map((f) => `<li>${face({ name: f.name }, "avatar")}<div><a href="#/company/${f.id}">${esc(f.name)}</a><span>${Math.round(f.icp_score)} points, ${esc(f.status_label.toLowerCase())}</span>${f.why?.snippet ? `<q>${esc(f.why.snippet)}</q>` : f.why ? `<span>${esc(f.why.claim)}</span>` : ""}</div></li>`).join("")}</ul>` : '<p class="pv-say">No company has passed yet.</p>'}</section>
        <section class="st-card"><header>${pic("activity")}<div><h2>Just happened</h2><p>Newest first.</p></div></header>
          <ul class="pv-log">${d.log.slice(0, 9).map((e) => `<li><time>${relTime(e.ts)}</time><div>${e.company ? `<a href="#/company/${e.company_id}">${esc(e.company)}</a>` : ""}<span>${esc(e.summary.replace(/ — /g, ": "))}</span></div></li>`).join("") || "<li><div><span>Nothing yet</span></div></li>"}</ul></section></div></div>`;
    $("#pv-on", box).onclick = (e) => withBusy(e.currentTarget, async () => { await setPaused(!d.paused); route(); });
  };
  await draw(); return draw;
}
// how one reply was read: the label, how sure, the exact words, and any doubt
const pvRead = (m) => `<li>${icon("check", "sm")}<span>Read as <b>${esc((m.label || CLASS_LABEL[m.classification] || "").toLowerCase())}</b>, ${pct(m.confidence)} sure</span></li>${m.why_words ? `<li>${icon("search", "sm")}<span>Because they wrote “${esc(m.why_words)}”</span></li>` : ""}${m.doubt ? `<li class="warn">${icon("alert", "sm")}<span>Not certain: ${esc(m.doubt.charAt(0).toLowerCase() + m.doubt.slice(1))}</span></li>` : ""}`;

// ------------------------------------------------------------------ Learning: the other three tabs
const LR_TABS = [["", "Rules"], ["scores", "Scores"], ["proof", "Proof"], ["tests", "Tests"]];
const lrTabs = (on) => `<div class="av-bar pv-tabs"><div class="work-tabs" role="tablist" aria-label="Learning">${LR_TABS.map(([k, l]) => `<button type="button" role="tab" data-lt="${k}" aria-selected="${k === on}" class="${k === on ? "active" : ""}">${l}</button>`).join("")}</div></div>`;
const wireLrTabs = (main) => $$("[data-lt]", main).forEach((b) => b.onclick = () => { location.hash = `#/learning${b.dataset.lt ? `?tab=${b.dataset.lt}` : ""}`; });
const pvHead = { scores: "How much you still change the agent's emails, and what it got wrong.", proof: "Check the agent against your own judgement, and see what its guards stopped.", tests: "Try the agent on practice companies, people and replies, and see what it gets right." };
async function learningTab(main, tab) {
  main.innerHTML = page(head("Learning & memory", pvHead[tab]), `${lrTabs(tab)}<div id="pv-body">${skeleton(4)}</div>`); wireLrTabs(main);
  await ({ scores: pvScores, proof: pvProof, tests: pvTests })[tab]($("#pv-body", main)); state.live = null;
}

async function pvScores(box) {
  const d = await api("GET", "/api/learning"), { points, now, before } = d.disagreement, wrong = d.wrong_calls;
  box.innerHTML = `<div class="st pv"><section class="st-card"><header>${pic("edit")}<div><h2>How much you change its emails</h2><p>0 means you sent it as written, 100 means you rewrote all of it. Lower is better.</p></div>${now == null ? "" : `<b class="pv-big">${now}</b>`}</header>
      ${points.length > 1 ? `<div class="pv-chart" id="pv-chart"></div><p class="lr-legend pv-leg"><span><i class="ln"></i>Average of the last five</span><span><i class="dt"></i>One email</span></p>` : `<p class="pv-say">${points.length ? "One email approved so far. The line starts with the second." : "Approve your first email and its score shows up here."}</p>`}
      ${before == null ? "" : `<p class="pv-say">${icon(now <= before ? "check" : "info", "sm")}${now < before ? `You change less than before: it was ${before}, now ${now}.` : now > before ? `You change more than before: it was ${before}, now ${now}.` : `Steady at ${now}.`}</p>`}</section>
    <section class="st-card"><header>${pic("alert")}<div><h2>What it got wrong</h2><p>Emails you rejected, emails held back, bounces, and companies where you overruled it.</p></div><b class="pv-big">${wrong.length}</b></header>
      ${wrong.length ? `<ul class="pv-list" id="pv-wrong"></ul>` : '<p class="pv-say">Nothing yet.</p>'}</section></div>`;
  if (wrong.length) { let n = 6; const w = $("#pv-wrong", box), list = () => { w.innerHTML = wrong.slice(0, n).map((x) => `<li>${pic({ rejected: "stop", held: "shield", bounced: "mailalert", overruled: "person" }[x.kind] || "alert")}<div><a href="#/company/${x.company_id}">${esc(x.company)}</a><span><b>${esc(x.label)}</b>, ${relTime(x.at)}</span><span>${esc(x.why)}</span></div></li>`).join("") + (wrong.length > n ? `<li class="more"><button type="button" class="btn k3">Show ${wrong.length - n} more</button></li>` : ""); const b = $(".more button", w); if (b) b.onclick = () => { n = wrong.length; list(); }; }; list(); }
  if (points.length > 1) pvChart($("#pv-chart", box), points);
}
// a single line over the emails in order, with a dot for each email and its story on hover or focus
function pvChart(host, points) {
  const draw = () => {
    const W = Math.max(280, host.clientWidth), H = 220, L = 34, R = 14, T = 12, B = 14, x = (i) => L + (i * (W - L - R)) / (points.length - 1), y = (v) => T + ((100 - v) * (H - T - B)) / 100;
    host.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Average change per email went from ${points[0].average} to ${points[points.length - 1].average} over ${points.length} emails">
      ${[0, 50, 100].map((v) => `<line class="gr" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${v}</text>`).join("")}
      <polyline class="ln" points="${points.map((p, i) => `${x(i).toFixed(1)},${y(p.average).toFixed(1)}`).join(" ")}"/>${points.map((p, i) => `<circle class="dt" cx="${x(i).toFixed(1)}" cy="${y(p.score).toFixed(1)}" r="4.5"/>`).join("")}</svg><div class="pv-tip" hidden></div>`;
    const tip = $(".pv-tip", host), show = (i) => { const p = points[i]; tip.innerHTML = `<b>${esc(p.company)}</b><span>Changed ${p.score} of 100, average ${p.average}</span>${p.reason ? `<span>You said: ${esc(p.reason)}</span>` : ""}${p.outcome ? `<span>Result: ${esc(p.outcome.replace(/_/g, " "))}</span>` : ""}`; tip.hidden = false; const w = tip.offsetWidth; tip.style.left = `${Math.max(0, Math.min(W - w, x(i) - w / 2))}px`; tip.style.top = `${y(p.score) > 100 ? y(p.score) - tip.offsetHeight - 12 : y(p.score) + 14}px`; $$("circle", host).forEach((c, j) => c.classList.toggle("on", j === i)); };
    host.onpointermove = (e) => { const at = e.clientX - host.getBoundingClientRect().left; show(Math.max(0, Math.min(points.length - 1, Math.round(((at - L) / (W - L - R)) * (points.length - 1))))); };
    host.onpointerleave = () => { tip.hidden = true; $$("circle", host).forEach((c) => c.classList.remove("on")); };
  };
  draw(); let w = host.clientWidth; const ro = new ResizeObserver(() => { if (!host.isConnected) return ro.disconnect(); if (Math.abs(host.clientWidth - w) > 4) { w = host.clientWidth; draw(); } }); ro.observe(host);
}

const PV_ASK = { fit: { h: "Is it a good fit?", p: "Judge the company yourself, then see if the agent agrees.", q: "Would you want this company as a customer?", yes: "Yes, good fit", no: "No", ic: "target" }, website: { h: "Did it read the website right?", p: "Open the website, then compare it with what the agent wrote down.", q: "Is this the right company, described correctly?", yes: "Yes, all correct", no: "No, something is wrong", ic: "globe" } };
// asks about one company after another in `host`; `onAnswer` gets each result
async function pvQuiz(host, k, onAnswer, said) {
  const a = PV_ASK[k], c = (await api("GET", `/api/proof/next?kind=${k}`)).question; if (!host.isConnected) return;
  host.innerHTML = `${said || ""}${c ? `<div class="pv-card"><div class="pv-co">${face({ name: c.name }, "avatar")}<div><b>${esc(c.name)}</b><a class="link" href="${esc(c.website || `https://${c.domain}`)}" target="_blank" rel="noopener">${esc(c.domain)} ${icon("external", "sm")}</a></div></div>${k === "website" && c.source === "finder" && c.source_detail ? `<p>${esc(c.source_detail)}</p>` : ""}${c.product ? `<p>${esc(c.product)}</p>` : ""}
      ${c.quotes.length ? `<ul class="pv-qs">${c.quotes.filter((q, i, a) => a.findIndex((y) => (y.snippet || y.claim) === (q.snippet || q.claim)) === i).slice(0, 3).map((q) => `<li><q>${esc(q.snippet || q.claim)}</q></li>`).join("")}</ul>` : ""}<p class="pv-ask">${a.q}</p><div class="pv-yn"><button type="button" class="btn k3" data-yn="yes">${icon("check", "sm")}${a.yes}</button><button type="button" class="btn k3" data-yn="no">${icon("x", "sm")}${a.no}</button></div></div>` : '<p class="pv-say">You have judged every company there is. New ones show up here.</p>'}`;
  $$("[data-yn]", host).forEach((b) => b.onclick = () => withBusy(b, async () => {
    const r = await api("POST", "/api/proof/judge", { company_id: c.id, kind: k, answer: b.dataset.yn }); onAnswer(r);
    await pvQuiz(host, k, onAnswer, `<p class="pv-res ${r.agreed ? "good" : "warn"}">${icon(r.agreed ? "check" : "info", "sm")}<span>${r.agreed ? `You and the agent agree on ${esc(r.name)}.` : `The agent saw ${esc(r.name)} differently.`}${r.score != null ? ` It gave ${Math.round(r.score)} points.` : ""}</span></p>`);
  }));
}
async function pvProof(box) {
  const d = await api("GET", "/api/proof"), score = (s) => s.answered ? `<div class="pv-score"><span class="st-tube" role="img" aria-label="You agreed ${s.agreed} of ${s.answered} times"><i class="ok" style="width:${Math.round((100 * s.agreed) / s.answered)}%"></i></span><b>${s.agreed} of ${s.answered}</b><span>you agreed</span></div>` : '<p class="pv-say">No answers yet. Ten give you a fair picture.</p>';
  const money = (v) => v < 0.01 && v > 0 ? "under $0.01" : `$${v.toFixed(2)}`;
  box.innerHTML = `<div class="st pv"><div class="st-two">${["fit", "website"].map((k) => { const a = PV_ASK[k]; return `<section class="st-card" data-quiz="${k}"><header>${pic(a.ic)}<div><h2>${a.h}</h2><p>${a.p}</p></div></header><div class="pv-sc">${score(d[k])}</div><div class="pv-quiz"></div>
        ${d[k].different.length ? `<h3 class="pv-h">Where you disagreed</h3><ul class="pv-list">${d[k].different.map((x) => `<li>${face({ name: x.company }, "avatar")}<div><a href="#/company/${x.company_id}">${esc(x.company)}</a><span>You said ${x.answer}, the agent said ${x.agent_answer}</span></div></li>`).join("")}</ul>` : ""}</section>`; }).join("")}</div>
    <section class="st-card"><header>${pic("shield")}<div><h2>What the guards stopped</h2><p>Counted from the records, never estimated.</p></div></header><ul class="pv-guards">${d.guards.map((g) => `<li class="${g.n ? "" : "none"}"><b>${g.n}</b><span>${esc(g.label)}</span></li>`).join("")}</ul></section>
    <section class="st-card"><header>${pic("db")}<div><h2>What it costs</h2><p>${d.cost.calls ? `${plural(d.cost.calls, "request")} to the AI, ${d.cost.tokens.toLocaleString("en-GB")} tokens.` : "Nothing so far. The built-in rules do the work, and they are free. Costs count once Groq is connected."}</p></div>${d.cost.calls ? `<b class="pv-big">${money(d.cost.total)}</b>` : ""}</header>${d.cost.per_call != null ? `<p class="pv-say">That is ${money(d.cost.per_call)} for each booked call.</p>` : ""}</section></div>`;
  const ask = (k) => pvQuiz($(`[data-quiz="${k}"] .pv-quiz`, box), k, (r) => { const s = d[k]; s.answered++; if (r.agreed) s.agreed++; $(`[data-quiz="${k}"] .pv-sc`, box).innerHTML = score(s); });
  await Promise.all([ask("fit"), ask("website")]);
}

// the two rubrics on made-up companies and people. Free and instant, so they simply run when the page opens
const PV_SAY = { qualified: "Good fit", disqualified: "Not a fit", needs_review: "You decide" };
const pvRubrics = (t) => `<div class="st-two pv-rub">${[["fit", "target", "Practice companies", "Does the company rubric make the right call?", (v) => PV_SAY[v]], ["people", "person", "Practice people", "Does the person rubric pick the right one from Hunter.io?", (v) => v || "Nobody, you decide"]].map(([k, ic, h, p, say]) => { const x = t[k];
  return `<section class="st-card"><header>${pic(ic)}<div><h2>${h}</h2><p>${p}</p></div></header><div class="pv-three one"><div class="${x.correct === x.total ? "good" : "bad"}"><b>${x.correct} of ${x.total}</b><span>right with your weights</span></div></div>
    <details class="how3"${x.correct < x.total ? " open" : ""}><summary><span>See every case</span>${icon("chevron", "sm")}</summary><div><ul class="pv-list pv-cases">${x.rows.map((r) => `<li class="${r.ok ? "ok" : "no"}">${pic(r.ok ? "tick" : "alert")}<div><b>${esc(r.name)}</b><span>${esc(say(r.got))}${r.points == null ? "" : `, ${r.points} points`}</span>${r.ok ? "" : `<span class="warn">Should be: ${esc(say(r.should))}</span>`}</div></li>`).join("")}</ul></div></details></section>`; }).join("")}</div>`;

async function pvTests(box) {
  let [d, rub] = await Promise.all([api("GET", "/api/evals"), api("GET", "/api/evals/rubrics").catch(() => null)]), show = "look"; const rules = JSON.parse(JSON.stringify(d.rules));
  const kinds = Object.entries(d.labels);
  const draw = () => {
    const L = d.latest, P = L?.previous, rows = L?.results || [], bad = rows.filter((x) => !x.ok || x.change || x.unasked), look = rows.filter((x) => bad.includes(x)), list = show === "all" ? rows : look;
    const diff = (a, b, less) => a === b ? "Same as last time" : `${a > b ? "Up" : "Down"} from ${b}${(a > b) !== !!less ? "" : ", worse"}`;
    box.innerHTML = `<div class="st pv">${rub ? pvRubrics(rub) : ""}<section class="st-card"><header>${pic("reply")}<div><h2>${d.cases} practice replies</h2><p>${d.model ? "Groq reads each one, and Sprinto checks what it would do next. This uses your Groq allowance." : "The built-in rules read each one, and Sprinto checks what they would do next. Free, and nothing is sent."}</p></div><button type="button" class="btn k3 primary" id="pv-run">${icon("play", "sm")}${d.progress ? "Continue" : L ? "Run it again" : "Run the test"}</button></header><p class="pv-say" id="pv-prog" role="status"${d.progress ? "" : " hidden"}>${icon("clock", "sm")}<span>${d.progress} of ${d.cases} read. Press Continue to finish the test.</span></p>
        ${L ? `<div class="pv-three"><div><b>${L.correct} of ${L.total}</b><span>handled right</span>${P ? `<small>${diff(L.correct, P.correct)}</small>` : ""}</div><div class="${L.wrong_unasked ? "bad" : "good"}"><b>${L.wrong_unasked}</b><span>wrong, without asking you</span><small>${L.wrong_unasked ? "This must be zero before you trust it" : "This must stay at zero"}</small></div><div><b>${rows.filter((x) => x.did === "ask").length}</b><span>brought to you to decide</span><small>Counted as right when the reply is unclear</small></div></div>
          <p class="pv-say">${icon("clock", "sm")}Last run ${relTime(L.created_at)}, read by ${L.engine === "rules" ? "the built-in rules" : "Groq"}.${L.by_rules ? ` Groq gave no usable answer to ${L.by_rules}, so the built-in rules read ${L.by_rules === 1 ? "it" : "them"}.` : ""}${P ? (L.rules_changed ? " Your reading rules changed since the run before." : " Same reading rules as the run before.") : ""}</p>` : `<p class="pv-say">Run it once to see how the agent reads. ${d.model ? "It takes about five minutes." : "It takes a few seconds."}</p>`}</section>
      ${L ? `<section class="st-card"><header><div><h2>Reply by reply</h2><p>What it did, next to what it should do.</p></div></header><div class="av-keys pv-keys"><button type="button" class="av-k plain" data-show="look" aria-pressed="${show === "look"}">Wrong or changed <b>${look.length}</b></button><button type="button" class="av-k plain" data-show="all" aria-pressed="${show === "all"}">All <b>${rows.length}</b></button></div>
        ${list.length ? `<ul class="pv-list pv-cases">${list.map((x) => `<li class="${x.ok ? "ok" : "no"}">${pic(x.ok ? "tick" : "alert")}<div><q>${esc(x.reply)}</q><span>Read as <b>${esc(x.label.toLowerCase())}</b>, ${x.certainty}% sure. ${esc(x.did_label)}.</span>${x.ok ? "" : `<span class="warn">Should be: ${esc(x.should_label.toLowerCase())}</span>`}${x.change ? `<span class="${x.change === "better" ? "good" : "warn"}">${x.change === "better" ? "Better than last time" : "Worse than last time"}</span>` : ""}</div></li>`).join("")}</ul>` : `<p class="pv-res good">${icon("check", "sm")}<span>Nothing wrong, and nothing changed since the last run.</span></p>`}</section>` : ""}
      <section class="st-card"><header>${pic("memory")}<div><h2>Change how it reads</h2><p>Give a phrase a fixed meaning. Save it, run the test again and compare.</p></div></header><div class="pv-rules" id="pv-rules"></div><button type="button" class="btn k3" id="pv-add">${icon("plus")}Add a phrase</button>
        <div class="field pv-notes"><label for="pv-notes">Notes for Groq (optional)</label><textarea id="pv-notes" class="textarea" rows="3" maxlength="2000" placeholder="e.g. A reply that names a colleague is a good sign">${esc(rules.notes)}</textarea>${d.model ? "" : '<span class="hint">Notes are used once Groq is connected. Phrases work now.</span>'}</div>
        <button type="button" class="btn k3 primary" id="pv-save">${icon("check")}Save reading rules</button></section>
      <div class="st-end"><div><b>Practise a whole conversation</b><p>Open a demo company in the Inbox, simulate a reply, then press Start again to go back to the first email.</p></div><a class="btn k3" href="#/inbox?f=all">Open the Inbox</a></div></div>`;
    $("#pv-run", box).onclick = (e) => withBusy(e.currentTarget, async () => {
      const prog = $("#pv-prog", box); let r, calm = 0;
      while (true) {  // Groq reads about ten a minute, so this goes in parts
        r = await api("POST", "/api/evals/run");
        if (r.finished || r.stopped || !box.isConnected) break;
        calm = r.done === d.progress ? calm + 1 : 0; d.progress = r.done;
        if (calm > 8) { r.stopped = "Groq is too busy right now."; break; }
        prog.hidden = false; prog.lastElementChild.textContent = `${r.done} of ${r.total} read. This takes about five minutes. Keep this page open.`;
        if (r.wait) await new Promise((ok) => setTimeout(ok, r.wait * 1000));
      }
      if (!box.isConnected) return;
      d = await api("GET", "/api/evals"); draw();
      if (r.stopped) toast(`${r.stopped} ${d.progress} of ${d.cases} are saved. Press Continue later`, "error"); else toast(`${d.latest.correct} of ${d.latest.total} handled right`);
    });
    $$("[data-show]", box).forEach((b) => b.onclick = () => { show = b.dataset.show; draw(); $(`[data-show="${show}"]`, box).focus({ preventScroll: true }); });
    const host = $("#pv-rules", box), lines = () => { host.innerHTML = rules.phrases.length ? rules.phrases.map((p, i) => `<div class="pv-rule"><input class="input" value="${esc(p.phrase)}" maxlength="120" placeholder="e.g. circle back" aria-label="When they write" data-ph="${i}"><span>means</span><select class="select" aria-label="It means" data-la="${i}">${kinds.map(([k, l]) => `<option value="${k}"${p.label === k ? " selected" : ""}>${esc(l)}</option>`).join("")}</select><button type="button" class="btn k3 icon" aria-label="Remove this phrase" data-rm="${i}">${icon("trash", "sm")}</button></div>`).join("") : '<p class="pv-say">No phrases of your own yet. The built-in ones are used.</p>';
      $$("[data-ph]", host).forEach((x) => x.oninput = () => { rules.phrases[+x.dataset.ph].phrase = x.value; }); $$("[data-la]", host).forEach((x) => x.onchange = () => { rules.phrases[+x.dataset.la].label = x.value; });
      $$("[data-rm]", host).forEach((x) => x.onclick = () => { rules.phrases.splice(+x.dataset.rm, 1); lines(); }); };
    lines();
    $("#pv-add", box).onclick = () => { rules.phrases.push({ phrase: "", label: "not_interested" }); lines(); $$("[data-ph]", host).pop().focus(); };
    $("#pv-notes", box).oninput = (e) => { rules.notes = e.target.value; };
    $("#pv-save", box).onclick = (e) => withBusy(e.currentTarget, async () => { const r = await api("PUT", "/api/evals/rules", rules); rules.phrases = r.phrases; rules.notes = r.notes; lines(); toast("Saved. Run the test again to compare"); });
  };
  draw();
}

// ------------------------------------------------------------------ an email the mail server never confirmed
const unsureCards = (list) => list.length ? `<div class="ig-errs pv-unsure">${list.map((x) => `<article class="ig-e">${pic("mailalert")}<div class="ig-eb"><h3>Did this email reach ${esc(x.company.name)}?</h3><p>The connection dropped while sending “${esc(x.subject)}”, so Sprinto can't be sure. It is never sent twice by itself. Look in your Sent folder, then say what you found.</p><div class="pv-yn"><button type="button" class="btn k3 primary" data-went="1" data-d="${x.id}">${icon("check", "sm")}It went out</button><button type="button" class="btn k3" data-went="" data-d="${x.id}">${icon("x", "sm")}It did not</button></div></div></article>`).join("")}</div>` : "";
const wireUnsure = (root, after) => $$("[data-went]", root).forEach((b) => b.onclick = () => withBusy(b, async () => { await api("POST", `/api/drafts/${b.dataset.d}/delivery`, { was_sent: !!b.dataset.went }); toast(b.dataset.went ? "Recorded as sent" : "Back in your queue. Send it when you are ready"); await after(); }));

// ------------------------------------------------------------------ a practice conversation, from the start
const restartPractice = (c, after) => modal({ title: "Start this practice again?", ic: "refresh", confirm: "Start again", desc: `${esc(c.name)} is a made-up company. Its replies, answers and calls are cleared, and its first email waits for your approval again.`,
  onConfirm: async () => { await api("POST", `/api/companies/${c.id}/restart-practice`); toast("Back to the first email"); await refreshMeta(); await after?.(); } });
