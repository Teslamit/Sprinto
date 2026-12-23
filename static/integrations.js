/* Integrations: what Sprinto is plugged into, what each connection would change, and how to switch it on.
   Keys never pass through this page. It only shows whether one is set on the server. */
"use strict";

// In the order a company moves through Sprinto. The left side brings facts in, the right side carries your approved work out.
const CONNS = {
  news: { name: "News", role: "Finds companies with new funding", on: "Reads funding headlines from Google News and TechCrunch.", stop: "The news search finds no companies.", extra: "It needs no key. You confirm each company's website before research starts." },
  web: { name: "Websites", role: "Researches each company", on: "Reads the public pages of each company.", now: "Website reading is switched off.", stop: "New companies stop at research.", extra: "Demo companies always use demo pages, never a real website." },
  hunter: { name: "Hunter.io", role: "Finds the right person", now: "For real companies, you find and add each contact yourself.", on: "Finds the decision-maker and checks their email address.", stop: "You add each contact yourself.", extra: "An address only counts as confirmed when Hunter has checked it.",
    get: [["Open your Hunter account and copy your API key.", "https://hunter.io/api-keys", "Open Hunter"]] },
  llm: { name: "Groq", role: "Scores companies and writes emails", now: "Fixed rules do the scoring and writing, so emails read like a template.", on: "Groq reads the research, scores the fit and writes each email.", stop: "Fixed rules take over, so emails read more like a template.", extra: "Anything written by the fixed rules is labelled “rules” in the app.",
    get: [["Create an API key in the Groq console and copy it.", "https://console.groq.com/keys", "Open Groq"]] },
  email: { name: "Email", role: "Sends the emails you approve", now: "Approved emails go to a practice outbox. Nobody receives them.", on: "Approved emails reach the real person.", stop: "Approved emails go to the practice outbox instead.", extra: "You still approve every email. Demo companies never get a real one.",
    get: [["Ask your email provider for its SMTP details: server, port, user name and password."]] },
  calendar: { name: "Google Calendar", role: "Books intro calls", now: "Calls go on a demo calendar. No invite is sent.", on: "Sprinto sees when you are free and sends the invite.", stop: "Calls go on the demo calendar instead.", extra: "Demo companies always use the demo calendar.",
    get: [["In Google Cloud, turn on the Google Calendar API and create an OAuth client.", "https://console.cloud.google.com/apis/credentials", "Open Google Cloud"], ["Sign in once with that client to get a refresh token."]] },
  crm: { name: "HubSpot", role: "Keeps your CRM up to date", now: "Records stay in Sprinto. HubSpot is not updated.", on: "Each company is saved in HubSpot too.", stop: "Records stay in Sprinto only.", extra: "Sprinto always keeps its own copy, and only says HubSpot was updated when HubSpot confirms it.",
    get: [["In HubSpot, create a private app that can read and write companies, then copy its access token.", "https://app.hubspot.com/l/private-apps", "Open HubSpot"]] },
  db: { name: "Database", role: "Stores all your work", now: "Everything is saved in one file on this computer.", off: "Work is saved in a temporary file, so it can change or disappear between visits.", on: "Everyone who opens Sprinto sees the same data.", stop: "Each copy of Sprinto keeps its own data.", extra: "Companies, emails, replies and calls are all stored here.",
    get: [["Create a Postgres database, for example with Neon, and copy its connection string.", "https://console.neon.tech/", "Open Neon"]] },
};
const CONN_LEFT = ["news", "web", "hunter", "llm"], CONN_RIGHT = ["email", "calendar", "crm", "db"];
// what to connect first: without a real contact and a real letter, nothing after them can work
const CONN_FIRST = ["hunter", "llm", "email", "calendar", "crm", "db", "web"];
const ENV_SAY = { HUNTER_API_KEY: "Your Hunter key", GROQ_API_KEY: "Your Groq key", SPRINTO_LLM_MODEL: "Optional: a different Groq model", SMTP_HOST: "Your provider's server", SMTP_PORT: "Usually 587", SMTP_USER: "Your user name", SMTP_PASSWORD: "Your password", SMTP_FROM: "The address you send from",
  OUTREACH_LIVE_SEND: "Set to true. This turns real sending on", GOOGLE_CLIENT_ID: "From your OAuth client", GOOGLE_CLIENT_SECRET: "From your OAuth client", GOOGLE_REFRESH_TOKEN: "From signing in once", GOOGLE_CALENDAR_ID: "Optional: your main calendar is used if empty", HUBSPOT_ACCESS_TOKEN: "Your private app's token", DATABASE_URL: "Your connection string", SPRINTO_DISABLE_WEB: "Set to false to read websites again" };
// three states in words and colour: on = the real service, part = works, but only inside Sprinto, off = nothing there
function connState(it) {
  if (it.status === "connected") return { s: "on", say: "Live" };
  if (it.status === "simulated") return { s: "part", say: "Demo only" };
  if (it.key === "db") return { s: "part", say: it.status === "disabled" ? "Temporary" : "This computer" };
  return { s: "off", say: it.status === "disabled" ? "Switched off" : "Not connected" };
}

// The service's own logo on a white tile, so the colours read the same in both themes. The dot says the state.
const connLogo = (k, st, dot = true) => `<span class="lg s-${st.s}"><img src="/static/logos/${k}.${k === "hunter" ? "png" : "svg"}?v=3" alt="" width="28" height="28">${dot ? "<i></i>" : ""}</span>`;

// ---- what went wrong, said once per cause instead of once per website
const CAUSES = [
  [/HTTP (401|403)\b/, "blocked", (n) => `${plural(n, "website")} blocked the visit`, "They turn away automated visitors, so the agent could not read them. Trying later sometimes works. If not, move on to another company."],
  [/HTTP 404\b/, "gone", (n) => `${plural(n, "page")} could not be found`, "The address may have changed. Check it on the company page."],
  [/HTTP (429|5\d\d)\b/, "down", (n) => `${plural(n, "website")} ${n === 1 ? "was" : "were"} too busy or down`, "This is usually short. Try again in a few minutes."],
  [/Could not reach|ConnectError|Timeout|timed out/i, "reach", (n) => `${plural(n, "website")} did not open`, "The address may be wrong, or the website is down. Check it on the company page."],
];
function errorGroups(errors) {
  const seen = new Set(), groups = new Map();
  for (const e of errors) {
    if (e.company_id) { if (seen.has(e.company_id) || e.company_status !== "failed") continue; seen.add(e.company_id); } // latest per company, and only while it is still stuck
    const c = CAUSES.find(([re]) => re.test(e.summary)), text = e.summary.replace(/^Failed after \d+ attempt\(s\): /, ""), key = c ? c[1] : text;
    if (!groups.has(key)) groups.set(key, { title: c?.[2], text, why: c?.[3] || "Open the company to see the step that stopped.", list: [] });
    groups.get(key).list.push(e);
  }
  return [...groups.values()];
}

// ---- the picture: every service wired into Sprinto. A live wire carries light the way the data moves, a demo wire is
// dashed because it never leaves Sprinto, and a missing one is cut so you can see where the plug goes.
function wireSvg(keys, by, out) {
  const cut = (y0, y1, t) => { const m = (a, b) => a + (b - a) * t, p = [[0, y0], [50, y0], [50, y1], [100, y1]], q = [0, 1, 2].map((i) => [m(p[i][0], p[i + 1][0]), m(p[i][1], p[i + 1][1])]), r = [0, 1].map((i) => [m(q[i][0], q[i + 1][0]), m(q[i][1], q[i + 1][1])]), s = [m(r[0][0], r[1][0]), m(r[0][1], r[1][1])], f = (x) => x.map((v) => v.toFixed(1)).join(" ");
    return [`M${f(p[0])}C${f(q[0])} ${f(r[0])} ${f(s)}`, `M${f(s)}C${f(r[1])} ${f(q[2])} ${f(p[3])}`]; };
  const wire = (k, i) => {
    const y = 50 + i * 100, hub = 170 + i * 20, [a, b] = out ? [hub, y] : [y, hub], st = connState(by[k]).s;
    const d = st === "off" ? `${cut(a, b, .3)[0]}${cut(a, b, .7)[1]}` : `M0 ${a}C50 ${a} 50 ${b} 100 ${b}`;
    return `<g class="w-${st}" data-w="${k}"><path class="w-e" d="${d}"/><path class="w-t" d="${d}"/><path class="w-h" d="${d}"/>${st === "on" ? `<path class="w-f" d="${d}" style="--i:${i}"/>` : ""}</g>`;
  };
  return `<svg class="ig-w" viewBox="0 0 100 400" preserveAspectRatio="none" aria-hidden="true">${keys.map(wire).join("")}</svg>`;
}

const copyText = async (text, btn) => {
  try { await navigator.clipboard.writeText(text); } catch { toast("Copying is blocked in this browser. Select the text instead.", "error"); return; }
  const was = btn.innerHTML; btn.innerHTML = `${icon("check", "sm")}Copied`; btn.classList.add("ok");
  setTimeout(() => { if (btn.isConnected) { btn.innerHTML = was; btn.classList.remove("ok"); } }, 1600);
};

function connPanel(it, hosted, reload) {
  const c = CONNS[it.key], st = connState(it), live = st.s === "on", now = it.status === "disabled" && c.off ? c.off : c.now;
  const names = it.env.map((e) => e.split("=")), step = (n, title, body) => `<li><i aria-hidden="true">${n}</i><div><h4>${title}</h4>${body}</div></li>`;
  const steps = [...(c.get || []).map(([say, url, label]) => [say, url ? `<a class="btn k3" href="${url}" target="_blank" rel="noopener noreferrer">${icon("external", "sm")}${label}</a>` : ""]),
    [hosted ? "In Vercel, open your project, then Settings, then Environment Variables. Add these names with your own values." : "Open the file named <b>.env</b> in the Sprinto folder and add these names with your own values.",
      `<ul class="ig-env">${names.map(([k]) => `<li><span><code>${esc(k)}</code><small>${esc(ENV_SAY[k] || "Your value")}</small></span><button class="btn ig-cp" type="button" data-copy="${esc(k)}" aria-label="Copy ${esc(k)}">${icon("copy", "sm")}Copy</button></li>`).join("")}</ul>${names.length > 1 ? `<button class="btn k3" type="button" data-copy="${esc(names.map(([k, v]) => `${k}=${v || ""}`).join("\n"))}">${icon("copy", "sm")}Copy all ${names.length} names</button>` : ""}`],
    [hosted ? "Redeploy the project so it reads the new values." : "Stop Sprinto and start it again so it reads the new values.", ""],
    ["Come back here and check.", `<button class="btn primary big3d" type="button" data-check>${icon("refresh")}Check the connection</button>`]];
  sidePanel({ title: esc(c.name), sub: esc(c.role), body: `
    <div class="ig-ps s-${st.s}">${connLogo(it.key, st)}<div><b>${live ? "Live" : st.say}</b><p>${esc(live ? c.on : now)}</p></div></div>
    ${it.failure ? `<div class="notice error">${icon("alert", "sm")}<div><b>Last problem, ${relTime(it.failure.at)}.</b> ${esc(it.failure.detail)}</div></div>` : ""}
    ${live ? `<dl class="ig-dl"><div><dt>If it stops</dt><dd>${esc(c.stop)}</dd></div><div><dt>Good to know</dt><dd>${esc(c.extra)}</dd></div></dl>`
      : `<div class="ig-gain"><span>${icon("check", "sm")}</span><div><b>After you connect it</b><p>${esc(c.on)} ${esc(c.extra)}</p></div></div>
    <div><h3 class="ig-h">How to connect it</h3><ol class="ig-steps">${steps.map(([t, b], i) => step(i + 1, t, b)).join("")}</ol></div>`}
    ${it.env.length ? `<p class="ig-safe">${icon("shield", "sm")}<span>Never type a key into this page or into a chat. Keys stay on the server, and Sprinto only shows whether one is set.</span></p>` : ""}`,
    onOpen: (el) => {
      $$("[data-copy]", el).forEach((b) => b.onclick = () => copyText(b.dataset.copy, b));
      const chk = $("[data-check]", el);
      if (chk) chk.onclick = () => withBusy(chk, async () => {
        const d = await api("GET", "/api/integrations"), fresh = d.items.find((x) => x.key === it.key);
        if (fresh?.status === "connected") { closePanel(false); toast(`${c.name} is connected`); reload(); }
        else toast(`${c.name} is not connected yet. ${hosted ? "Redeploy after you add the values." : "Restart Sprinto after you add the values."}`, "error");
      });
    } });
}

async function pageIntegrations(main) {
  const d = await api("GET", "/api/integrations"), by = Object.fromEntries(d.items.map((it) => [it.key, it])), reload = () => pageIntegrations(main);
  const count = (s) => d.items.filter((it) => connState(it).s === s).length, live = d.items.filter((it) => connState(it).s === "on");
  const todo = CONN_FIRST.filter((k) => by[k] && connState(by[k]).s !== "on"), next = todo[0], groups = errorGroups(d.recent_errors), broken = await api("GET", "/api/problems");
  const node = (k) => { const c = CONNS[k], st = connState(by[k]); return `<button type="button" class="ig-n s-${st.s}" data-conn="${k}">${connLogo(k, st, false)}<span><b>${esc(c.name)}</b><small>${st.say}</small></span></button>`; };
  const tally = [["on", count("on"), "live"], ["part", count("part"), "only inside Sprinto"], ["off", count("off"), "not connected"]].filter((x) => x[1]);
  const nowSay = (k) => (by[k].status === "disabled" && CONNS[k].off) || CONNS[k].now;
  const failed = (it) => it.failure ? `<div class="notice error">${icon("alert", "sm")}<div>Last problem, ${relTime(it.failure.at)}: ${esc(it.failure.detail)}</div></div>` : "";
  // the one to do first gets the full before and after; the rest wait in short rows, with the same detail in their panel
  const first = (k) => { const c = CONNS[k], it = by[k]; return `<article class="ig-c"><header>${connLogo(k, connState(it))}<div><h3>${esc(c.name)}</h3><p>${esc(c.role)}</p></div><em class="ig-first">Start here</em></header>
      <div class="ig-ba"><div class="ba-n"><b>Now</b><p>${esc(nowSay(k))}</p></div><span class="ba-a" aria-hidden="true">${icon("arrow", "sm")}</span><div class="ba-t"><b>After you connect it</b><p>${esc(c.on)}</p></div></div>${failed(it)}
      <button type="button" class="btn k3 primary" data-conn="${k}">${icon("plug", "sm")}Connect ${esc(c.name)}</button></article>`; };
  const row = (k) => { const c = CONNS[k], it = by[k]; return `<li class="ig-r">${connLogo(k, connState(it))}<div><h3>${esc(c.name)}</h3><p>${esc(nowSay(k))}</p>${failed(it)}</div><button type="button" class="btn k3" data-conn="${k}" aria-label="Connect ${esc(c.name)}">${icon("plug", "sm")}Connect</button></li>`; };
  main.innerHTML = page(head("Integrations", next ? "See what Sprinto is plugged into, and what to connect next." : "Everything is connected."), `<div class="ig">
    <section class="card ig-map" aria-label="Connections">
      <div class="ig-top"><ul class="ig-tally">${tally.map(([s, n, w]) => `<li class="s-${s}"><i></i><b>${n}</b><span>${w}</span></li>`).join("")}</ul></div>
      <div class="ig-stage"><h3 class="ig-cap l">Finds and writes</h3><h3 class="ig-cap r">Sends and saves</h3>
        <div class="ig-col">${CONN_LEFT.map(node).join("")}</div>${wireSvg(CONN_LEFT, by, false)}
        <div class="ig-hub" aria-hidden="true"><span class="hub3">${icon("check")}</span><b>Sprinto</b></div>
        ${wireSvg(CONN_RIGHT, by, true)}<div class="ig-col r">${CONN_RIGHT.map(node).join("")}</div></div>
    </section>
    ${todo.length ? `<section><div class="ig-sh"><h2>Connect next</h2><p>Sprinto works without these. Each one replaces a demo or a manual step.</p></div><div class="ig-todo">${first(next)}${todo.length > 1 ? `<ul class="ig-rows">${todo.slice(1).map(row).join("")}</ul>` : ""}</div></section>` : ""}
    ${live.length ? `<section><div class="ig-sh"><h2>Working now</h2></div><div class="ig-live">${live.map((it) => { const c = CONNS[it.key]; return `<button type="button" class="ig-l" data-conn="${it.key}">${connLogo(it.key, connState(it))}<span><b>${esc(c.name)}</b><small>${esc(c.on)}</small></span>${icon("chevron", "sm")}</button>`; }).join("")}</div></section>` : ""}
    <section><div class="ig-sh"><h2>Problems to look at</h2></div>${groups.length || broken.length ? `<div class="ig-errs">${problemCards(broken)}${groups.map((g, i) => { const cs = g.list.filter((e) => e.company_id); return `<article class="ig-e">${pic("alert", "bad")}<div class="ig-eb"><h3>${esc(g.title ? g.title(g.list.length) : g.text)}</h3><p>${esc(g.why)}</p>
        ${cs.length ? `<ul class="ig-co">${cs.map((e) => `<li><a href="#/company/${e.company_id}" title="${esc(fmtDateTime(e.ts))}">${face({ name: e.company })}<span><b>${esc(e.company)}</b><small>${relTime(e.ts)}</small></span></a></li>`).join("")}</ul>
        <button type="button" class="btn k3" data-retry-g="${i}">${icon("refresh", "sm")}${cs.length === 1 ? "Try it again" : `Try all ${cs.length} again`}</button>` : ""}</div></article>`; }).join("")}</div>`
      : `<div class="ig-ok">${pic("tick")}<div><b>Nothing is stuck</b><p>If a service or a website fails, it shows up here with the way to fix it.</p></div></div>`}</section></div>`);
  $$("[data-conn]", main).forEach((b) => {
    b.onclick = () => connPanel(by[b.dataset.conn], d.hosted, reload);
    if (b.classList.contains("ig-n")) { const w = $(`[data-w="${b.dataset.conn}"]`, main), lit = (v) => () => w?.classList.toggle("lit", v); b.onmouseenter = b.onfocus = lit(true); b.onmouseleave = b.onblur = lit(false); }
  });
  wireProblems(main, reload);
  $$("[data-retry-g]", main).forEach((b) => b.onclick = () => withBusy(b, async () => {
    const cs = groups[+b.dataset.retryG].list.filter((e) => e.company_id); let ok = 0;
    for (const e of cs) { try { await api("POST", `/api/companies/${e.company_id}/resume`, {}); ok++; } catch { /* counted below */ } }
    toast(`Trying ${plural(ok, "company")} again${ok < cs.length ? `. ${cs.length - ok} could not be started` : ""}`, ok ? "ok" : "error"); reload();
  }));
  state.live = null;
}
