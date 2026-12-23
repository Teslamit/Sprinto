/* Agent activity: the agents as a line of stations, then one card per company saying what was done, how it ended and
   what you can do about it. The full log keeps every single event for anyone who wants to check. */
"use strict";

// key, what it does, icon, colour, what its number counts
const AV_TEAM = [["research", "Reads the website", "globe", "#2f6de0", "websites read"], ["qualify", "Checks the fit", "radar", "#6a5be0", "companies checked"], ["contacts", "Finds the person", "user", "#0c86a3", "contact searches"], ["personalize", "Writes the email", "edit", "#8a4fd0", "emails written"],
  ["you", "You approve", "check", "#c07712", "waiting for you"], ["reply", "Reads replies", "inbox", "#b8479a", "replies read"], ["schedule", "Suggests call times", "calendar", "#178a5b", "calls suggested"], ["crm", "Updates records", "store", "#50709f", "records updated"]];
const AV_GROUPS = [["all", "Everything", "#3f7df0"], ["needs", "Needs you", "#d98a1f"], ["failed", "Didn't finish", "#d9506a"], ["working", "Working now", "#2a9db0"], ["done", "Done", "#23a86f"]];
const avTime = (ms) => ms == null ? "" : ms < 1000 ? "Under a second" : `About ${Math.round(ms / 1000)} sec`;

// One agent step in plain words: what came out of it, and whether that is good news
function avStep(s) {
  const say = (AV_TEAM.find(([k]) => k === s.agent) || [0, agentLabel(s.agent), "tool"]), t = s.summary || "", it = (title, note, tone, ic = say[2]) => ({ title, note, tone, ic });
  if (s.status === "running") return it(say[1], "Working on it now", "info", "refresh");
  if (s.status === "queued") return it(say[1], "Up next", "off");
  if (s.status === "cancelled") return it(say[1], "Stopped", "off", "stop");
  if (s.status === "failed") { const c = CAUSES.find(([re]) => re.test(s.error || t)); return it(c ? c[2](1).replace(/^1 /, "The ") : `${say[1]}: didn't finish`, c ? "" : (s.error || t).replace(/^Failed: /, ""), "bad", "alert"); }
  let m;
  if (s.agent === "research") return it("Read the website", (m = t.match(/^(\d+) facts/)) ? `${m[1]} facts found` : "", "info");
  if (s.agent === "qualify" && (m = t.match(/^(\w+) \(([\d.]+)\)/))) return it({ qualified: "Good fit", disqualified: "Not a fit", needs_review: "Not sure it fits" }[m[1]] || t, `${Math.round(m[2])} of 100`, { qualified: "good", disqualified: "off" }[m[1]] || "you");
  if (s.agent === "contacts") { if (/^No /.test(t)) return it("No contact found", "Add one yourself", "you"); m = t.match(/^(.+?), (.+)$/); return it(`Found ${m ? m[1] : t}`, m ? m[2] : "", "good"); }
  if (s.agent === "personalize") return it("Email written", (m = t.match(/ v(\d+)/)) && +m[1] > 1 ? `Version ${m[1]}` : "", "good");
  if (s.agent === "reply") return it("Read the reply", t.split(" → ")[0], "info");
  if (s.agent === "schedule") return it("Suggested call times", "", "good");
  if (s.agent === "crm") return it("Record updated", "", "off");
  return it(say[1], t, "info");
}
// Everything one agent did in one step, without the noise: the same search under six job titles is one line, a rule check
// says which rules were met, and moving to the next stage needs no line of its own.
const RULE_SAY = { b2b_saas: "B2B SaaS", funding: "Funding", enterprise: "Enterprise customers", compliance_pressure: "Compliance pressure", expansion: "Expansion", hiring: "Security hiring" };
const RULE_MET = { met: ["good", "check", "met"], partial: ["part", "check", "partly met"], unknown: ["none", "", "not known"], unmet: ["bad", "x", "not met"], not_met: ["bad", "x", "not met"], failed: ["bad", "x", "not met"] };
function avLines(s, evs, head) {
  const hunts = evs.map((e) => e.summary.match(/^Hunter search: (.+?) → (\d+) people/)).filter(Boolean), out = [];
  const chips = (list) => `<span class="av-ch">${list.join("")}</span>`;
  let asked = false;
  // every retry fails for the same reason, so it is said once, with how often it was tried
  const tries = evs.filter((e) => e.kind === "retry").length + 1, seen = new Set();
  for (const e of evs) {
    if (e.kind === "transition" || e.kind === "retry") continue;
    if (/^Hunter search: /.test(e.summary)) {
      if (!asked) { asked = true; out.push(`<li><span>Looked on Hunter for ${plural(hunts.length, "role")}</span>${chips(hunts.map(([, role, n]) => `<i class="${+n ? "good" : "none"}">${esc(role[0].toUpperCase() + role.slice(1))}<b>${n} found</b></i>`))}</li>`); }
      continue;
    }
    if (/^ICP /.test(e.summary)) {
      const c = e.detail?.criteria || [], why = e.summary.split("%. ")[1];
      if (c.length) out.push(`<li><span>Checked against your ${plural(c.length, "rule")}</span>${chips(c.map((x) => { const [t, ic, say] = RULE_MET[x.status] || ["none", "", x.status]; return `<i class="${t}">${ic ? icon(ic, "sm") : ""}${esc(RULE_SAY[x.id] || x.name || x.id.replace(/_/g, " "))}<b>${esc(say)}</b></i>`; }))}</li>`);
      else if (why) out.push(`<li><span>${esc(why)}</span></li>`);
      continue;
    }
    const p = plainEvent(e), same = p.title === head.title;
    if (same && (!p.note || tries > 1)) continue;
    if (seen.has(p.title + p.note)) continue;
    seen.add(p.title + p.note);
    out.push(`<li class="tn-${p.tone}"><span>${same ? "" : esc(p.title)}</span>${p.note ? `<em>${esc(p.note)}</em>` : ""}</li>`);
  }
  if (tries > 1) out.push(`<li><span>Tried ${tries} times</span></li>`);
  return out.join("");
}
function avStory(x, ev) {
  const at = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }), parts = [];
  // tidying up our own record is only worth a stage when nothing else happened
  const real = x.steps.filter((s) => s.agent !== "crm"), saved = x.steps.filter((s) => s.agent === "crm").length;
  for (const s of real.length ? real : x.steps.slice(-1)) {
    const h = avStep(s), mine = ev.filter((e) => e.task_id === s.id), when = mine[0]?.ts || s.finished_at || s.created_at;
    parts.push(`<li class="tn-${h.tone}">${pic(h.ic, h.tone, { spin: h.ic === "refresh" })}<div><header><b>${esc(h.title)}</b>${h.note ? `<span>${esc(h.note)}</span>` : ""}<time title="${esc(fmtDateTime(when))}">${at(when)}</time></header><ul>${avLines(s, mine, h)}</ul></div></li>`);
  }
  return `<ol class="av-st">${parts.join("")}</ol>${saved && real.length ? `<p class="av-sv">${icon("check", "sm")}Saved to the company record</p>` : ""}
    ${ev.length ? `<details class="av-raw"><summary>${icon("list", "sm")}Technical record, ${plural(ev.length, "entry")}${icon("chevron", "sm")}</summary><ol>${ev.map((e) => `<li><time>${new Date(e.ts).toLocaleTimeString("en-GB")}</time><b>${esc(agentLabel(e.agent))}</b><span>${esc(e.summary)}</span></li>`).join("")}</ol></details>` : ""}`;
}
// What you can do next for this company, if anything
function avNext(r) {
  if (!r.latest) return "";
  const draft = r.steps.map((s) => s.agent === "personalize" && (s.summary || "").match(/#(\d+)/)).filter(Boolean).pop(), mail = `#/approvals${draft ? `?draft=${draft[1]}` : ""}`, co = `#/company/${r.company_id}`;
  const [label, href] = { awaiting_approval: ["Review the email", mail], approved: ["Send the email", mail], needs_review: ["Decide", co], contact_missing: ["Add a contact", co], replied: ["Read the reply", "#/inbox"], meeting_pending: ["Pick a time", "#/inbox"], follow_up_due: ["Open company", co], rejected: ["Open company", co] }[r.status] || [];
  if (r.group === "failed") { const s = r.steps.filter((x) => ["failed", "cancelled"].includes(x.status)).pop(); return s ? `<button class="btn k3 primary" type="button" data-again="${s.id}">${icon("refresh")}${s.status === "cancelled" ? "Carry on" : "Try again"}</button>` : ""; }
  return label && r.group === "needs" ? `<a class="btn k3 primary" href="${href}">${label}</a>` : "";
}
function avCard(r) {
  const last = [...new Map(r.steps.map((s) => [s.agent, s])).values()], main = last.filter((s) => s.agent !== "crm"), steps = (main.length ? main : last).map(avStep);
  const tone = { needs: "you", failed: "bad", working: "info", done: "good" }[r.group], word = { needs: r.why, failed: r.why, working: "Working on it now", done: r.note || "Done, nothing for you to do" }[r.group];
  return `<article class="av-c tn-${tone}" data-run="${r.steps[0].id}"><header>${face({ name: r.company }, "avatar")}<div class="av-n"><h3><a href="#/company/${r.company_id}">${esc(r.company)}</a>${demoTag(r)}</h3><p><i></i>${esc(word)}</p></div>
      <div class="av-x"><time title="${esc(fmtDateTime(r.at))}">${relTime(r.at)}</time>${avNext(r)}</div></header>
    <ol class="av-s">${steps.map((s) => `<li class="tn-${s.tone}">${pic(s.ic, s.tone, { spin: s.ic === "refresh" })}<div><b>${esc(s.title)}</b>${s.note ? `<small>${esc(s.note)}</small>` : ""}</div></li>`).join("")}</ol>
    <details class="av-d"><summary><span class="when-shut">See every step</span><span class="when-open">Show less</span>${icon("chevron", "sm")}</summary><div class="av-l"></div></details></article>`;
}

async function pageActivity(main, r) {
  const q = r.query, live = q.view === "live", log = !live && (q.view === "log" || !!q.kind);
  // links from older pages still land in the right place
  const f = { show: q.show || (q.status === "failed" ? "failed" : "all"), agent: q.agent || "", find: "", n: 10, kind: q.kind || "" };
  const setQ = () => history.replaceState(null, "", `#/activity${(() => { const p = new URLSearchParams(); if (log) p.set("view", "log"); if (live) p.set("view", "live"); if (!log && f.show !== "all") p.set("show", f.show); if (f.agent) p.set("agent", f.agent); if (f.kind) p.set("kind", f.kind); return p.size ? `?${p}` : ""; })()}`);
  main.innerHTML = page(head("Agent activity", "See what the agents did for each company, and what still needs you."), `<div class="av">
    <section class="av-line" aria-label="What each agent does"><svg class="av-pipe" aria-hidden="true"></svg><div class="av-go" aria-hidden="true"></div><ol id="av-team"></ol><p class="av-cap">This is the path every company takes, from its website to a call. An email never leaves until you approve it.</p></section>
    <div class="av-bar"><div class="work-tabs" role="tablist" aria-label="How to show it"><button role="tab" type="button" aria-selected="${live}" class="${live ? "active" : ""}" data-view="live">Live now</button><button role="tab" type="button" aria-selected="${!log && !live}" class="${log || live ? "" : "active"}" data-view="">By company</button><button role="tab" type="button" aria-selected="${log}" class="${log ? "active" : ""}" data-view="log">Full log</button></div>
      ${log || live ? "" : `<label class="av-f">${icon("search", "sm")}<input class="input" type="search" id="av-q" placeholder="Find a company" aria-label="Find a company"></label>`}</div>
    <div id="av-prob" class="ig-errs"></div><div id="av-keys" class="av-keys" role="group" aria-label="Show"></div><div id="av-list"></div></div>`);
  $$("[data-view]", main).forEach((b) => b.onclick = () => { location.hash = `#/activity${b.dataset.view ? `?view=${b.dataset.view}` : ""}`; });

  // ---- the line of agents: how often each ran. Press one to see only its work.
  const team = async () => {
    const stats = Object.fromEntries((await api("GET", "/api/agents")).map((a) => [a.agent, a])), m = state.meta || {};
    if (!$("#av-team")) return;
    $("#av-team").innerHTML = AV_TEAM.map(([k, does, ic, tone, label]) => {
      if (k === "you") return `<li style="--o:${tone}"><a class="av-t you" href="#/approvals">${pic("mail", m.awaiting_approval ? "you" : "good", { size: "big" })}<b>${m.awaiting_approval || 0}</b><span>${label}</span></a></li>`;
      const a = stats[k] || {}, busy = (a.running || 0) + (a.queued || 0);
      return `<li style="--o:${tone}"${busy ? ' class="live"' : ""}><button type="button" class="av-t" data-ag="${k}" title="${does}${a.p50_ms != null ? `. ${avTime(a.p50_ms)} each time` : ""}" aria-pressed="${f.agent === k}">${pic(busy ? "refresh" : ic, "", { size: "big", spin: busy })}<b>${a.succeeded || 0}</b><span>${label}</span>${busy ? `<small>${busy} in progress</small>` : a.failed ? `<small class="bad">${a.failed} ${a.failed === 1 ? "try" : "tries"} failed</small>` : ""}</button></li>`;
    }).join("");
    avFlow($(".av-line", main));
    $$("[data-ag]", main).forEach((b) => b.onclick = () => { f.agent = f.agent === b.dataset.ag ? "" : b.dataset.ag; f.n = 10; $$("[data-ag]", main).forEach((x) => x.setAttribute("aria-pressed", x.dataset.ag === f.agent)); setQ(); log ? draw.log() : draw.runs(); });
  };
  const only = () => f.agent ? `<button type="button" class="av-off" data-off>${icon("x", "sm")}Only: ${esc(AV_TEAM.find(([k]) => k === f.agent)?.[1] || agentLabel(f.agent))}</button>` : "";
  const wireOff = () => { const b = $("[data-off]", main); if (b) b.onclick = () => { const t = $(`[data-ag="${f.agent}"]`, main); if (t) t.click(); else { f.agent = ""; setQ(); log ? draw.log() : draw.runs(); } }; };

  let runs = [], last = null, seq = 0;
  const loadRuns = async () => {
    runs = (await api("GET", "/api/activity/runs?limit=400")).runs;
    // a round that only updated our own record is bookkeeping: its outcome belongs on the round before it
    const bare = (x) => x.steps.every((s) => s.agent === "crm");
    runs = runs.filter((x, i) => { if (!bare(x)) return true; const prev = runs.slice(i + 1).find((y) => y.company_id === x.company_id && !bare(y)); if (!prev) return true; if (x.latest) Object.assign(prev, { latest: true, group: x.group, why: x.why }); return false; });
    // an older try is history: only a company's newest run can still be stuck or waiting
    for (const x of runs) {
      if (x.group === "failed" && (!x.latest || !["failed", "cancelled"].includes(x.status))) { x.group = "done"; x.note = "Didn't finish, but the company has moved on since"; }
      else if (x.latest && x.status === "cancelled" && x.group === "done" && x.steps.some((s) => s.status === "cancelled")) { x.group = "failed"; x.why = "You stopped this one"; }
      if (!x.latest && x.group === "done" && !x.note) x.note = "An earlier round. A newer one replaced it";
      if (x.group === "failed" && x.steps.some((s) => s.status === "failed")) { const c = CAUSES.find(([re]) => re.test(x.why)); if (c) x.why = c[3]; }
    }
  };
  const draw = {
    runs() {
      const open = $$(".av-d[open]", main).map((x) => x.closest("[data-run]").dataset.run);
      const base = runs.filter((x) => (!f.agent || x.steps.some((s) => s.agent === f.agent)) && (!f.find || x.company.toLowerCase().includes(f.find))), n = (g) => g === "all" ? base.length : base.filter((x) => x.group === g).length;
      const list = f.show === "all" ? base : base.filter((x) => x.group === f.show);
      $("#av-keys").innerHTML = AV_GROUPS.filter(([k]) => k === "all" || k === f.show || n(k)).map(([k, l, c]) => `<button type="button" class="av-k" style="--t:${c}" data-g="${k}" aria-pressed="${k === f.show}"><i></i>${l}<b>${n(k)}</b></button>`).join("") + only();
      const day = (iso) => new Date(iso).toLocaleDateString("en-CA"), name = (k) => k === day(Date.now()) ? "Today" : k === day(Date.now() - 864e5) ? "Yesterday" : new Date(`${k}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
      let d = "";
      $("#av-list").innerHTML = list.length ? list.slice(0, f.n).map((x) => { const k = day(x.at), h = k !== d ? `<h2 class="av-day">${name(d = k)}</h2>` : ""; return h + avCard(x); }).join("") + (list.length > f.n ? `<button type="button" class="btn k3 av-more" id="more">Show ${Math.min(10, list.length - f.n)} more</button>` : "")
        : `<div class="card">${empty({ ic: "activity", title: f.find ? "No company with that name" : runs.length ? "Nothing here" : "The agents haven't worked yet", text: f.find ? "Check the spelling, or clear the search box to see everyone." : runs.length ? "Nothing matches this choice. Press Everything to see it all." : "Add companies in Discovery and each one shows up here.", actions: runs.length ? "" : '<a class="btn k3 primary" href="#/discovery">Find companies</a>' })}</div>`;
      $$("[data-g]", main).forEach((b) => b.onclick = () => { f.show = b.dataset.g; f.n = 10; setQ(); draw.runs(); $(`[data-g="${f.show}"]`, main)?.focus({ preventScroll: true }); });
      if ($("#more")) $("#more").onclick = () => { f.n += 10; draw.runs(); };
      $$("[data-again]", main).forEach((b) => b.onclick = () => withBusy(b, async () => { await api("POST", `/api/tasks/${b.dataset.again}/retry`); toast("On it. The agents are trying again"); state.settle = Math.max(state.settle, 3); await loadRuns(); team(); draw.runs(); }));
      $$(".av-d", main).forEach((el) => { el.ontoggle = () => el.open && steps(el); if (open.includes(el.closest("[data-run]").dataset.run)) el.open = true; });
      wireOff();
    },
    async log(more) {
      const KINDS = [["", "Everything"], ["decision", "Decisions"], ["tool", "Look-ups"], ["transition", "Moves"], ["approval", "Your approvals"], ["gate", "Stopped emails"], ["learning", "Learning"], ["error", "Problems"]], mine = ++seq;
      $("#av-keys").innerHTML = KINDS.map(([k, l]) => `<button type="button" class="av-k plain" data-kd="${k}" aria-pressed="${f.kind === k}">${l}</button>`).join("") + only();
      $$("[data-kd]", main).forEach((b) => b.onclick = () => { f.kind = b.dataset.kd; setQ(); draw.log().then(() => $(`[data-kd="${f.kind}"]`, main)?.focus({ preventScroll: true })); });
      wireOff();
      const p = new URLSearchParams({ limit: 60 }); if (f.agent) p.set("agent", f.agent); if (f.kind) p.set("kind", f.kind); if (more && last) p.set("before", last);
      const rows = await api("GET", `/api/activity?${p}`);
      if (mine !== seq || !$("#av-list")) return;
      if (rows.length) last = rows[rows.length - 1].id;
      draw.rows = more ? [...draw.rows, ...rows] : rows;
      $("#av-list").innerHTML = draw.rows.length ? `<div class="timeline av-l">${eventDays(draw.rows)}</div>${rows.length < 60 ? "" : '<button type="button" class="btn k3 av-more" id="more">Load older</button>'}` : `<div class="card">${empty({ ic: "activity", title: "Nothing here", text: "Nothing of this kind has happened yet." })}</div>`;
      if ($("#more")) $("#more").onclick = (e) => withBusy(e.currentTarget, () => draw.log(true));
    } };
  // every recorded event of one run, loaded when you open it
  const steps = async (el) => {
    const box = $(".av-l", el); if (box.dataset.ok) return; box.dataset.ok = "1";
    const x = runs.find((y) => String(y.steps[0].id) === el.closest("[data-run]").dataset.run), ids = new Set(x.steps.map((s) => s.id));
    try { const ev = (await api("GET", `/api/activity?company_id=${x.company_id}&limit=500`)).filter((e) => ids.has(e.task_id)).reverse(); box.innerHTML = avStory(x, ev); }
    catch (e) { delete box.dataset.ok; box.innerHTML = `<p class="error-text">${esc(e.message)}</p>`; }
  };
  const problems = async () => { const list = await api("GET", "/api/problems"), box = $("#av-prob", main); if (!box) return; const key = JSON.stringify(list); if (box.dataset.key === key) return; box.dataset.key = key; box.hidden = !list.length; box.innerHTML = problemCards(list); wireProblems(box, problems); };
  if (live) {
    const [, again] = await Promise.all([team(), liveNow($("#av-list")), problems()]);
    $("#av-keys")?.remove();
    // pressing an agent here opens its work, since this view has no list to narrow down
    $$("[data-ag]", main).forEach((b) => b.onclick = () => { location.hash = `#/activity?agent=${b.dataset.ag}`; });
    let n = 0; state.live = async () => { if (!agentsBusy() && ++n % 4) return; await again(); await problems(); };
    return;
  }
  problems();
  if (log) await Promise.all([team(), draw.log()]);
  else { await Promise.all([team(), loadRuns()]); if (!$("#av-list")) return; draw.runs(); $("#av-q").oninput = (e) => { f.find = e.target.value.trim().toLowerCase(); f.n = 10; draw.runs(); }; }
  state.live = async () => { if (!agentsBusy()) return; await team(); if (log) { if (scrollY < 200) await draw.log(); } else if (!$(".av-d[open]", main)) { await loadRuns(); if ($("#av-list")) draw.runs(); } };
}
