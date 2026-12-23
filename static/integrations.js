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
  email: { name: "Gmail", logo: "gmail", role: "Sends your emails and reads the replies", on: "Approved emails leave from your Gmail, and replies to them arrive in the Inbox.", stop: "Approved emails stay unsent until you sign in again.", extra: "You still approve every email. Demo companies never get a real one." },
  calendar: { name: "Google Calendar", role: "Books intro calls", on: "Sprinto sees when you are busy, offers only free times and puts each call in your calendar.", stop: "No time is offered or booked until you sign in again.", extra: "Demo companies always use the demo calendar." },
  crm: { name: "HubSpot", role: "Keeps your CRM up to date", now: "Records stay in Sprinto. HubSpot is not updated.", on: "Each company is saved in HubSpot too.", stop: "Records stay in Sprinto only.", extra: "Sprinto always keeps its own copy, and only says HubSpot was updated when HubSpot confirms it.",
    get: [["In HubSpot, create a private app that can read and write companies, then copy its access token.", "https://app.hubspot.com/l/private-apps", "Open HubSpot"]] },
  db: { name: "Database", role: "Stores all your work", now: "Everything is saved in one file on this computer.", off: "Work is saved in a temporary file, so it can change or disappear between visits.", on: "Everyone who opens Sprinto sees the same data.", stop: "Each copy of Sprinto keeps its own data.", extra: "Companies, emails, replies and calls are all stored here.",
    get: [["Create a Postgres database, for example with Neon, and copy its connection string.", "https://console.neon.tech/", "Open Neon"]] },
};
const CONN_LEFT = ["news", "web", "hunter", "llm"], CONN_RIGHT = ["email", "calendar", "crm", "db"];
// what to connect first: without a real contact and a real letter, nothing after them can work
const CONN_FIRST = ["hunter", "llm", "email", "calendar", "crm", "db", "web"];
const ENV_SAY = { HUNTER_API_KEY: "Your Hunter key", GROQ_API_KEY: "Your Groq key", SPRINTO_LLM_MODEL: "Optional: a different Groq model", SPRINTO_PASSWORD: "A password you choose. It closes the site to everyone else",
  GOOGLE_CLIENT_ID: "The client ID from Google", GOOGLE_CLIENT_SECRET: "The client secret from Google", HUBSPOT_ACCESS_TOKEN: "Your private app's token", DATABASE_URL: "Your connection string", SPRINTO_DISABLE_WEB: "Set to false to read websites again" };
// three states in words and colour: on = the real service, part = works, but only inside Sprinto, off = nothing there
function connState(it) {
  const g = it.google;
  if (g?.connected && it.status !== "connected") return { s: "part", say: g.needs_password ? "Password needed" : g.expired ? "Sign in again" : !g[it.key === "email" ? "gmail" : "calendar"] ? "Not allowed yet" : "Sending is off" };
  if (it.status === "connected") return { s: "on", say: "Live" };
  if (it.status === "simulated") return { s: "part", say: "Demo only" };
  if (it.key === "db") return { s: "part", say: it.status === "disabled" ? "Temporary" : "This computer" };
  return { s: "off", say: it.status === "disabled" ? "Switched off" : "Not connected" };
}

// The service's own logo on a white tile, so the colours read the same in both themes. The dot says the state.
const connLogo = (k, st, dot = true) => `<span class="lg s-${st.s}"><img src="/static/logos/${CONNS[k].logo || k}.${k === "hunter" ? "png" : "svg"}?v=3" alt="" width="28" height="28">${dot ? "<i></i>" : ""}</span>`;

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

// ---- Google: one sign-in for Gmail and Calendar. The words follow where you are, so there is only ever one next step.
function googleConns(by) {
  const g = by.email.google, c = CONNS.email, same = !g.connected ? null : g.needs_password ? "Blocked, because anyone with the link can open this site." : g.expired ? "Google signed Sprinto out. Sign in again to carry on." : null;
  Object.assign(c, by.email.smtp ? { name: "Email", logo: "email", role: "Sends the emails you approve", on: "Approved emails reach the real person.", stop: "Approved emails go to the practice outbox instead." }
    : { name: "Gmail", logo: "gmail", role: "Sends your emails and reads the replies", on: "Approved emails leave from your Gmail, and replies to them arrive in the Inbox.", stop: "Approved emails stay unsent until you sign in again." });
  c.now = same || (g.gmail ? "Connected. Replies are read, but sending is still off." : "Approved emails go to a practice outbox. Nobody receives them.");
  CONNS.calendar.now = same || "Calls go on a demo calendar. No invitation is sent.";
}
// what Google's page sent back, in words
const API_OFF = (name) => [`The ${name} API is still switched off in your Google project. Switch it on, wait a minute and sign in again`, "error"];
const GOOGLE_BACK = { ok: ["Gmail and Google Calendar are connected", "ok"], only_gmail: ["Gmail is connected. The calendar boxes were not ticked, so calls stay on the demo calendar", "ok"], only_calendar: ["Google Calendar is connected. The Gmail boxes were not ticked, so emails stay in practice mode", "ok"],
  denied: ["Nothing was connected, because the sign-in was cancelled", "error"], scopes: ["Nothing was allowed on Google's page. Sign in again and tick the boxes", "error"], state: ["The sign-in took too long or started in another window. Please try again", "error"], signed_out: ["The sign-in took too long. Please try again", "error"],
  setup: ["Add the client ID and secret first", "error"], password: ["Set a password for this site first", "error"], api_gmail: API_OFF("Gmail"), api_calendar: API_OFF("Google Calendar"), client: ["Google did not accept the client ID and secret. Check both values", "error"], failed: ["Google could not finish the sign-in. Please try again", "error"] };
const googleBtn = (say) => `<a class="g-in" href="/api/google/connect"><img src="/static/logos/google.svg?v=1" alt="" width="20" height="20">${say}</a>`;

function googlePanel(it, hosted, reload) {
  const g = it.google, st = connState(it), c = CONNS[it.key], mail = it.key === "email", mine = mail ? g.gmail : g.calendar;
  const out = (url, say) => `<a class="btn k3" href="${url}" target="_blank" rel="noopener noreferrer">${icon("external", "sm")}${say}</a>`;
  const env = (names) => `<ul class="ig-env">${names.map((k) => `<li><span><code>${k}</code><small>${ENV_SAY[k]}</small></span><button class="btn ig-cp" type="button" data-copy="${k}" aria-label="Copy ${k}">${icon("copy", "sm")}Copy</button></li>`).join("")}</ul>`;
  const where = hosted ? "In Vercel, open your project, then Settings, then Environment Variables. Add these names with your own values." : "Open the file named <b>.env</b> in the Sprinto folder and add these names with your own values.";
  const again = hosted ? "Redeploy the project so it reads the new values." : "Stop Sprinto and start it again so it reads the new values.";
  const check = `<button class="btn primary big3d" type="button" data-check>${icon("refresh")}Check the setup</button>`;
  const list = (steps) => `<ol class="ig-steps">${steps.map(([t, b], i) => `<li><i aria-hidden="true">${i + 1}</i><div><h4>${t}</h4>${b || ""}</div></li>`).join("")}</ol>`;
  const safe = (say) => `<p class="ig-safe">${icon("shield", "sm")}<span>${say}</span></p>`;
  const reads = safe(`${mail ? "Sprinto only opens messages from people you emailed with it. It never marks, moves or deletes anything." : "Sprinto sees when you are busy, not what you are doing. It only changes the calls it booked itself."} You type your Google password on Google's own page, never here.`);
  const row = (title, say, ctl = "") => `<div class="gm-sw"><div><b>${title}</b><p>${say}</p></div>${ctl}</div>`;
  let body;
  if (g.connected && !g.needs_password) {
    const rows = g.expired ? `<div class="notice error">${icon("alert", "sm")}<div><b>Google signed Sprinto out.</b> Sign in again to carry on. ${mail ? "Nothing you approved was lost." : "Your booked calls are still in your calendar."}</div></div>${googleBtn("Sign in with Google again")}`
      : !mine ? `<div class="notice warn">${icon("alert", "sm")}<div><b>${c.name} was not allowed yet.</b> Sign in again and tick both ${mail ? "Gmail" : "calendar"} boxes on Google's page.</div></div>${googleBtn("Sign in with Google again")}`
      : mail ? row("Send approved emails for real", g.sending ? "On. An email leaves only after you approve it." : "Off. Approved emails go to the practice outbox.", `<button type="button" class="lr-sw" role="switch" id="gm-on" aria-checked="${g.sending}" aria-label="Send approved emails for real"><span>${g.sending ? "On" : "Off"}</span><i></i></button>`)
        + row("Read the replies", g.checked_at ? `Last looked ${relTime(g.checked_at)}.` : "It starts once you have sent a first email.", `<button type="button" class="btn k3" id="gm-look">${icon("refresh", "sm")}Look now</button>`)
      : row("Offer only free times", "On. Busy times in your calendar are never offered.") + row("Send calendar invitations", it.invites ? "On. The invitation goes out once a call is confirmed." : "Off, because real emails are off. Calls still land in your own calendar.", it.invites ? "" : `<button type="button" class="btn k3" id="gc-mail">${icon("mail", "sm")}Open Gmail</button>`);
    body = `${rows}<dl class="ig-dl"><div><dt>If it stops</dt><dd>${c.stop}</dd></div><div><dt>Good to know</dt><dd>${c.extra}${mail ? ' To try it without writing to a prospect, use the <a href="#/settings?tab=approvals">test inbox</a>.' : ""}</dd></div></dl>${reads}
      <button type="button" class="btn k3" id="g-off">${icon("x", "sm")}Disconnect Google</button>`;
  } else {
    const gain = `<div class="ig-gain"><span>${icon("check", "sm")}</span><div><b>After you connect it</b><p>${c.on} ${c.extra}</p></div></div>`;
    if (g.ready && g.needs_password) body = `${gain}<div><h3 class="ig-h">First, set a password for this site</h3><p class="gm-p">Anyone with the link can open Sprinto right now. Without a password they could send emails and book calls as you.</p>${list([[where, env(["SPRINTO_PASSWORD"])], [again], ["Sign in to Sprinto with that password, then come back here.", check]])}</div>`;
    else if (g.ready) body = `${gain}<div><h3 class="ig-h">Connect Gmail and Calendar together</h3><p class="gm-p">On Google's page, pick your account and tick all four boxes: send email, view email, see your busy times, and add events. One sign-in covers both.</p>${googleBtn("Sign in with Google")}</div>${reads}`;
    else body = `${gain}<div><h3 class="ig-h">How to connect Gmail and Calendar</h3>${list([
      ["Open Google's quick setup while signed in with the account you want to use. Make a project and choose Web application, not Desktop: a Desktop client works on your own computer only, never on a web link. Copy the client ID and secret, because Google shows the secret only once.", out("https://console.cloud.google.com/auth/overview/personal", "Open Google setup")],
      ["In the same project, switch on both APIs.", `<div class="gm-two">${out("https://console.cloud.google.com/apis/library/gmail.googleapis.com", "Open Gmail API")}${out("https://console.cloud.google.com/apis/library/calendar-json.googleapis.com", "Open Calendar API")}</div>`],
      ["Open the client you made and add this address under Authorized redirect URIs.", `<ul class="ig-env"><li><span><code>${esc(g.return_address)}</code><small>Copy it exactly</small></span><button class="btn ig-cp" type="button" data-copy="${esc(g.return_address)}" aria-label="Copy the address">${icon("copy", "sm")}Copy</button></li></ul>${out("https://console.cloud.google.com/auth/clients", "Open clients")}`],
      [where, env(it.env)], [again], ["Come back here and check. Then you sign in with Google once for both.", check]])}</div>${safe("Never type a key into this page or into a chat. Keys stay on the server, and Sprinto only shows whether one is set.")}`;
  }
  sidePanel({ title: c.name, sub: c.role, body: `<div class="ig-ps s-${st.s}">${connLogo(it.key, st)}<div><b>${g.address ? esc(g.address) : st.say}</b><p>${esc(st.s !== "on" ? (g.connected && !mine && !g.expired && !g.needs_password ? "Connected, but without " + c.name + "." : c.now) : mail ? "Sending and reading replies." : "Reading busy times and booking calls.")}</p></div></div>${body}`,
    onOpen: (el) => {
      const read = async (key = it.key) => { const d = await api("GET", "/api/integrations"), by = Object.fromEntries(d.items.map((x) => [x.key, x])); googleConns(by); return by[key]; };
      const show = async (key) => { const fresh = await read(key); closePanel(false); reload(); return fresh; };
      $$("[data-copy]", el).forEach((b) => b.onclick = () => copyText(b.dataset.copy, b));
      const on = (sel, fn) => { const b = $(sel, el); if (b) b.onclick = () => withBusy(b, () => fn(b)); };
      on("[data-check]", async () => {
        const fresh = await read();
        if (fresh.google.ready === g.ready && fresh.google.needs_password === g.needs_password) toast(`The new values are not there yet. ${hosted ? "Redeploy after you add them." : "Restart Sprinto after you add them."}`, "error");
        else { reload(); googlePanel(fresh, hosted, reload); }
      });
      const sw = $("#gm-on", el);
      if (sw) sw.onclick = async () => {
        if (!g.sending && !await modal({ title: "Send real emails from now on?", desc: `Every email you approve will leave from <b>${esc(g.address)}</b> and reach the real person.${g.calendar ? " Calendar invitations for confirmed calls go out too." : ""}`, confirm: "Switch sending on", ic: "mail" })) return;
        try { await api("POST", "/api/gmail/sending", { on: !g.sending }); const fresh = await show(); toast(fresh.google.sending ? "Approved emails now leave from your Gmail" : "Sending is off. Approved emails go to the practice outbox"); googlePanel(fresh, hosted, reload); } catch (e) { toast(e.message, "error"); }
      };
      on("#gm-look", async () => { const r = await api("POST", "/api/mailbox/check?force=true"); await refreshMeta(); toast(r.new ? `${plural(r.new, "new reply", "new replies")}. See the Inbox` : "No new replies"); });
      on("#gc-mail", async () => { const fresh = await read("email"); googlePanel(fresh, hosted, reload); });
      const off = $("#g-off", el);
      if (off) off.onclick = async () => {
        if (!await modal({ title: "Disconnect Google?", desc: `Sprinto stops ${[g.gmail && "sending and reading emails", g.calendar && "booking in your calendar"].filter(Boolean).join(" and ")} at once. Your conversations and calls stay in Sprinto.`, confirm: "Disconnect", danger: true })) return;
        try { const r = await api("POST", "/api/google/disconnect"); await show(); toast(r.cancelled_at_google ? "Google is disconnected" : "Google is disconnected here. You can also remove Sprinto in your Google account, under third-party access"); } catch (e) { toast(e.message, "error"); }
      };
    } });
}

function connPanel(it, hosted, reload) {
  if (it.key === "calendar" || (it.key === "email" && !it.smtp)) return googlePanel(it, hosted, reload);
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

async function pageIntegrations(main, r) {
  const [d, broken] = await Promise.all([api("GET", "/api/integrations"), api("GET", "/api/problems")]), by = Object.fromEntries(d.items.map((it) => [it.key, it])), reload = () => pageIntegrations(main);
  googleConns(by);
  const count = (s) => d.items.filter((it) => connState(it).s === s).length, live = d.items.filter((it) => connState(it).s === "on");
  const todo = CONN_FIRST.filter((k) => by[k] && connState(by[k]).s !== "on"), next = todo[0], groups = errorGroups(d.recent_errors);
  const node = (k) => { const c = CONNS[k], st = connState(by[k]); return `<button type="button" class="ig-n s-${st.s}" data-conn="${k}">${connLogo(k, st, false)}<span><b>${esc(c.name)}</b><small>${st.say}</small></span></button>`; };
  const tally = [["on", count("on"), "live"], ["part", count("part"), "only inside Sprinto"], ["off", count("off"), "not connected"]].filter((x) => x[1]);
  const nowSay = (k) => (by[k].status === "disabled" && CONNS[k].off) || CONNS[k].now;
  const failed = (it) => it.failure ? `<div class="notice error">${icon("alert", "sm")}<div>Last problem, ${relTime(it.failure.at)}: ${esc(it.failure.detail)}</div></div>` : "";
  // the one to do first gets the full before and after; the rest wait in short rows, with the same detail in their panel
  const first = (k) => { const c = CONNS[k], it = by[k]; return `<article class="ig-c"><header>${connLogo(k, connState(it))}<div><h3>${esc(c.name)}</h3><p>${esc(c.role)}</p></div><em class="ig-first">Start here</em></header>
      <div class="ig-ba"><div class="ba-n"><b>Now</b><p>${esc(nowSay(k))}</p></div><span class="ba-a" aria-hidden="true">${icon("arrow", "sm")}</span><div class="ba-t"><b>After you connect it</b><p>${esc(c.on)}</p></div></div>${failed(it)}
      <button type="button" class="btn k3 primary" data-conn="${k}">${icon("plug", "sm")}${it.google?.connected ? "Open" : "Connect"} ${esc(c.name)}</button></article>`; };
  const row = (k) => { const c = CONNS[k], it = by[k]; return `<li class="ig-r">${connLogo(k, connState(it))}<div><h3>${esc(c.name)}</h3><p>${esc(nowSay(k))}</p>${failed(it)}</div><button type="button" class="btn k3" data-conn="${k}" aria-label="Connect ${esc(c.name)}">${icon("plug", "sm")}${it.google?.connected ? "Open" : "Connect"}</button></li>`; };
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
  const came = r?.query?.google;
  if (came && GOOGLE_BACK[came]) { // back from Google's page: say how it went, and clear it so a reload does not repeat it
    history.replaceState(null, "", "#/integrations"); state.at = location.hash;
    toast(...GOOGLE_BACK[came]); connPanel(came === "only_calendar" ? by.calendar : by.email, d.hosted, reload);
  }
}
