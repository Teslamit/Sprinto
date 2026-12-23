/* Sprinto Growth Agent — single-page frontend (no build step, no framework). */
"use strict";

// ------------------------------------------------------------------ utilities
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ICONS and DUO come from icons.js (Phosphor Icons)
const icon = (n, cls = "") => `<svg class="svg ph ${cls}" viewBox="0 0 256 256" aria-hidden="true">${ICONS[n] || ""}</svg>`;

// Answers asked for early: when the app opens, and when the pointer rests on a link. Each is used once, within a few
// seconds, and all are thrown away as soon as anything is changed.
const early = new Map(), EARLY_MS = 6000;
function askEarly(paths) {
  for (const p of paths) if (!(Date.now() - early.get(p)?.t < EARLY_MS)) early.set(p, { t: Date.now(), res: fetch(p).then((r) => (r.ok ? r.json() : Promise.reject(r))).then((data) => ({ data }), () => null) });
}
async function api(method, path, body, opts = {}) {
  if (method !== "GET") early.clear();
  else {
    const hit = early.get(path); early.delete(path);
    const got = hit && Date.now() - hit.t < EARLY_MS && await hit.res;
    if (got) return got.data; // a failed early answer is simply asked again below, where errors are explained
  }
  const init = { method, headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
  if (method !== "GET") state.settle = 3; // work may have been queued: keep refreshing for a few ticks
  let res;
  try { res = await fetch(path, init); }
  catch { throw Object.assign(new Error(method === "GET" ? "Can't reach the server. Check your connection, then try again."
    : "Can't reach the server, so this wasn't saved. Check your connection, then try again."), { network: true }); }
  if (method !== "GET") early.clear(); // also what was asked while this change was being saved
  let data = null;
  const text = await res.text();
  try { data = text ? JSON.parse(text) : null; } catch { data = { detail: text }; }
  if (!res.ok) {
    if (res.status === 401 && data?.sign_in) { state.dirty = false; location.href = "/login"; return new Promise(() => {}); }
    const err = new Error(errorText(res.status, data, method));
    err.status = res.status; err.data = data;
    if (!opts.quiet) throw err;
    throw err;
  }
  if (method !== "GET" && !path.startsWith("/api/worker/")) pump();
  return data;
}

// Errors say what went wrong and what to do next, in the user's terms (never a bare status code).
function errorText(status, data, method) {
  let msg = data?.detail;
  if (Array.isArray(msg)) {  // form validation: name the field that needs fixing
    msg = msg.map((d) => {
      const field = String((d.loc || []).filter((x) => x !== "body").slice(-1)[0] || "").replace(/_/g, " ");
      const why = String(d.msg || "is not valid").replace(/^Value error, /, "");
      return field ? `${field[0].toUpperCase()}${field.slice(1)}: ${why}` : why;
    }).join(" · ");
  }
  if (typeof msg === "string" && msg && !/^<|Internal Server Error/i.test(msg)) return msg;
  if (status === 404) return "That item no longer exists. It may have been removed; refresh to see the latest.";
  if (status === 409) return "Someone or something changed this a moment ago. Refresh to see the latest, then try again.";
  if (status === 429) return "Too many requests at once. Wait a few seconds, then try again.";
  if (status >= 500) return method === "GET" ? "The server hit a problem loading this. Try again in a moment."
    : "The server hit a problem, so this may not have been saved. Refresh to check, then try again.";
  return `This didn't work (error ${status}). Try again.`;
}

// On a serverless host (Vercel) an instance is paused between requests, and the agents with it. While there is
// work, keep one long request open so the agents keep running. Local servers never need this.
let pumping = false;
function pump() {
  const m = state.meta;
  if (pumping || !m?.serverless) return;
  pumping = true;
  fetch("/api/worker/keepalive?seconds=25", { method: "POST" })
    .then((r) => r.ok ? r.json() : { busy: false }).catch(() => ({ busy: false }))
    .then((r) => { pumping = false; if (r.busy && (r.searching || document.visibilityState === "visible")) pump(); });
}

// Confirmations say what happened and, where useful, offer the obvious next place to go.
// An action is a link ({ label, href }) or an Undo ({ label: "Undo", undo: async () => ... }). A toast with Undo stays
// longer and pauses while the pointer or keyboard focus is on it, so there is always time to take it back.
function toast(message, type = "ok", action = null) {
  const acts = [].concat(action || []);
  const el = document.createElement("div");
  el.className = `toast ${type === "error" ? "error" : ""}`;
  el.innerHTML = `${icon(type === "error" ? "alert" : "check")}<div class="toast-msg">${esc(message)}</div>${acts.length ? `<div class="toast-acts">${acts.map((a, i) =>
    a.undo ? `<button class="toast-undo" type="button" data-a="${i}">${icon("undo", "sm")}${esc(a.label || "Undo")}</button>` : `<a class="toast-act" href="${a.href}">${esc(a.label)}</a>`).join("")}</div>` : ""}`;
  $("#toasts").appendChild(el);
  let left = type === "error" ? 7000 : acts.some((a) => a.undo) ? 9000 : acts.length ? 6500 : 3500, timer = null, since = 0;
  const dismiss = () => { clearTimeout(timer); el.classList.add("out"); setTimeout(() => el.remove(), reducedMotion() ? 0 : 200); };
  const run = () => { since = Date.now(); timer = setTimeout(dismiss, left); };
  const hold = () => { if (timer) { clearTimeout(timer); timer = null; left = Math.max(1500, left - (Date.now() - since)); } };
  el.addEventListener("mouseenter", hold); el.addEventListener("mouseleave", run);
  el.addEventListener("focusin", hold); el.addEventListener("focusout", run);
  el.querySelectorAll(".toast-act").forEach((a) => a.addEventListener("click", dismiss));
  el.querySelectorAll(".toast-undo").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true; b.innerHTML = '<span class="spinner"></span>Undoing';
    try { await acts[+b.dataset.a].undo(); dismiss(); }
    catch (e) { dismiss(); toast(`Couldn't undo: ${e.message}`, "error"); }
  }));
  run();
}

// Approve and send: the click is the approval, so the email leaves at once. The toast says where it stands, the next
// email opens meanwhile, and a failed send puts this one back in the queue with the reason.
const outbox = new Map();
function scheduleSend({ key, who, run, onSent, onUndo }) {
  if (outbox.has(key)) return; // already on its way
  const el = document.createElement("div");
  el.className = "toast sending"; el.setAttribute("role", "status");
  el.innerHTML = `<span class="spinner" aria-hidden="true"></span><div class="toast-msg">Sending to <b>${esc(who)}</b></div>`;
  $("#toasts").appendChild(el);
  outbox.set(key, { who });
  (async () => {
    try { const res = await run(); el.remove(); await onSent?.(res); outbox.delete(key); refreshMeta(); }
    catch (e) { el.remove(); outbox.delete(key); toast(`Not sent to ${who}: ${e.message}`, "error"); onUndo?.(true); }
  })();
}

// The button you pressed confirms the result itself ("Sent ✓") before the item leaves: a clear, satisfying finish.
async function doneMorph(btn, label) {
  if (!btn?.isConnected) return;
  btn.style.minWidth = `${btn.offsetWidth}px`;
  btn.classList.add("btn-done"); btn.disabled = true;
  btn.innerHTML = `<svg class="svg done-check" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg><span>${esc(label)}</span>`;
  await new Promise((r) => setTimeout(r, reducedMotion() ? 300 : 560));
}

function modal({ title, desc = "", body = "", confirm = "Confirm", cancel = "Cancel", danger = false, wide = false, ic = danger ? "alert" : "question", onConfirm, onOpen }) {
  return new Promise((resolve) => {
    const ov = document.createElement("div");
    ov.className = "overlay";
    ov.innerHTML = `<div class="modal dlg ${wide ? "wide" : ""}" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="modal-head">${pic(ic)}<div><h3>${esc(title)}</h3>${desc ? `<p>${desc}</p>` : ""}</div><button type="button" class="dlg-x" data-x aria-label="Close">${icon("x")}</button></div>
      ${body ? `<div class="modal-body">${body}</div>` : ""}
      <div class="modal-error error-text" role="alert"></div>
      <div class="modal-foot"><button type="button" class="btn k3" data-x>${esc(cancel)}</button>${confirm ? `<button type="button" class="btn k3 ${danger ? "danger" : "primary"}" data-ok>${esc(confirm)}</button>` : ""}</div></div>`;
    document.body.appendChild(ov);
    const close = (v) => { ov.remove(); document.removeEventListener("keydown", onKey); removeEventListener("hashchange", onLeave); resolve(v); };
    const onKey = (e) => { if (e.key === "Escape") close(null); }, onLeave = () => close(null); // a dialog belongs to its page
    document.addEventListener("keydown", onKey); addEventListener("hashchange", onLeave);
    ov.addEventListener("mousedown", (e) => { if (e.target === ov) close(null); });
    $$("[data-x]", ov).forEach((b) => b.onclick = () => close(null));
    const ok = $("[data-ok]", ov);
    if (ok) ok.onclick = async () => {
      const errEl = $(".modal-error", ov);
      errEl.textContent = "";
      ok.disabled = true; const label = ok.innerHTML; ok.innerHTML = `<span class="spinner"></span>`;
      try {
        const v = onConfirm ? await onConfirm(ov) : true;
        if (v === false) { ok.disabled = false; ok.innerHTML = label; return; }
        close(v ?? true);
      } catch (e) { errEl.textContent = e.message; ok.disabled = false; ok.innerHTML = label; }
    };
    if (onOpen) onOpen(ov);
    setTimeout(() => ($("input,textarea,select", ov) || ok || $(".modal-foot [data-x]", ov))?.focus(), 30);
  });
}

// A yes or no question before something is lost.
const ask = (title, desc, confirm, cancel = "Keep editing") => modal({ title, desc, confirm, cancel, danger: true });

function openMenu(anchor, items) {
  $$(".menu").forEach((m) => m.remove());
  const m = document.createElement("div");
  m.className = "menu";
  m.innerHTML = items.map((it, i) => it.hint ? `<div class="hint small">${esc(it.hint)}</div>` :
    `<button type="button" role="menuitem" data-i="${i}" ${it.disabled ? 'aria-disabled="true"' : ""}>${it.icon ? (it.sub ? pic(it.icon) : icon(it.icon, "sm")) : ""}<span>${esc(it.label)}${it.sub ? `<small>${esc(it.sub)}</small>` : ""}</span></button>`).join("");
  m.setAttribute("role", "menu"); document.body.appendChild(m);
  const r = anchor.getBoundingClientRect();
  const below = innerHeight - r.bottom - 12, h = m.offsetHeight, up = h > below && r.top > below; m.style.maxHeight = `${Math.max(180, up ? r.top - 12 : below)}px`;
  m.style.top = `${(up ? Math.max(8, r.top - Math.min(h, r.top - 12) - 4) : r.bottom + 4) + window.scrollY}px`;
  m.style.left = `${Math.max(8, Math.min(r.left + window.scrollX, window.innerWidth - m.offsetWidth - 8))}px`;
  m.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-i]"); if (!b || b.getAttribute("aria-disabled")) return;
    m.remove(); anchor.isConnected && anchor.focus({ preventScroll: true }); items[+b.dataset.i].onClick?.();
  });
  const list = $$("button", m); list.find((b) => !b.getAttribute("aria-disabled"))?.focus({ preventScroll: true });
  m.addEventListener("keydown", (e) => { const at = list.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); m.remove(); anchor.focus?.({ preventScroll: true }); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); list[(at + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length]?.focus(); } });
  setTimeout(() => document.addEventListener("click", function off(e) { if (!m.contains(e.target)) { m.remove(); document.removeEventListener("click", off); } }), 0);
}

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
// Play an exit animation (class from styles.css) and resolve when it ends; instant when motion is reduced.
function motionOut(el, cls, ms = 250) {
  return new Promise((resolve) => {
    if (!el || reducedMotion()) return resolve();
    let done = false; const end = () => { if (!done) { done = true; resolve(); } };
    el.addEventListener("animationend", end, { once: true }); setTimeout(end, ms);
    el.classList.add(cls);
  });
}

async function withBusy(btn, fn) {
  if (!btn || btn.disabled) return;
  const html = btn.innerHTML; btn.disabled = true;
  btn.innerHTML = `<span class="spinner"></span>${btn.classList.contains("icon") ? "" : `<span>${btn.textContent.trim()}</span>`}`;
  try { return await fn(); }
  catch (e) { toast(e.message, "error"); }
  finally { if (btn.isConnected) { btn.disabled = false; btn.innerHTML = html; } }
}

function relTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso), s = (Date.now() - d.getTime()) / 1000;
  if (s < 0) { const f = -s; if (f < 3600) return `in ${Math.round(f / 60)}m`; if (f < 86400) return `in ${Math.round(f / 3600)}h`; return `in ${Math.round(f / 86400)}d`; }
  if (s < 45) return "just now"; if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`; if (s < 86400 * 7) return `${Math.round(s / 86400)}d ago`;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
const fmtDateTime = (iso) => iso ? new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";
const IST_FMT = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
const fmtIST = (iso) => iso ? IST_FMT.format(new Date(iso)).replace(",", "") + " IST" : "—";
const pct = (v) => v == null ? "—" : `${Math.round(v * 100)}%`;
const plural = (n, w, many) => `${n} ${n === 1 ? w : many ? many : /[^aeiou]y$/.test(w) ? w.slice(0, -1) + "ies" : w + "s"}`;

const STATUS_TONE = {
  new: "", researching: "blue live", qualifying: "blue live", finding_contact: "blue live", drafting: "blue live",
  qualified: "blue", needs_review: "amber", contact_missing: "amber", rejected: "amber", cancelled: "amber", follow_up_due: "amber", nurture: "amber",
  failed: "red", disqualified: "", closed_lost: "", opted_out: "",
  awaiting_approval: "accent", approved: "accent", sent: "green", replied: "blue", meeting_pending: "blue", meeting_booked: "green",
};
const WORKING = new Set(["new", "researching", "qualifying", "finding_contact", "drafting"]);
const statusPill = (status, label) => `<span class="pill ${STATUS_TONE[status] ?? ""}">${esc(label || state.meta?.status_labels?.[status] || status)}</span>`;
// ---- deal path: where a company is on the way from website to booked meeting (the product's signature element)
const PATH_STAGES = ["Research", "Qualify", "Contact", "Draft", "Send", "Reply", "Meeting"];
const FAILED_AT = { research: 0, qualify: 1, contacts: 2, personalize: 3, reply: 5, schedule: 5 };
function pathState(c) {
  const s = c.status;
  const at = (i, mode, note) => ({ i, mode, note });
  switch (s) {
    case "new": case "researching": return at(0, "active", "Researching the website");
    case "qualifying": return at(1, "active", "Scoring against your ICP");
    case "needs_review": return at(1, "blocked", "Not enough public information: your call");
    case "disqualified": return at(1, "stopped", "Not a fit for the ICP");
    case "finding_contact": return at(2, "active", "Finding the decision-maker");
    case "qualified": return at(1, "waiting", "Qualified. No email lookup yet: it is outside the search's top picks");
    case "contact_missing": return at(2, "blocked", "No contact found. Add one");
    case "drafting": return at(3, "active", "Writing the first email");
    case "awaiting_approval": case "approved": return at(3, "you", "Draft waiting for your approval");
    case "rejected": return at(3, "blocked", "Draft rejected. Regenerate or edit");
    case "sent": case "follow_up_due": case "nurture": return at(5, "waiting", s === "follow_up_due" ? "Follow-up due" : s === "nurture" ? "Out of office. Follow up later" : "Waiting for a reply");
    case "replied": case "meeting_pending": return at(5, "you", "Prospect replied. The next step is yours");
    case "meeting_booked": return at(6, "done", "Intro call booked");
    case "closed_lost": return at(5, "stopped", "Not interested. Closed");
    case "opted_out": return at(5, "stopped-red", "Opted out. No further contact");
    case "failed": case "cancelled": return at(FAILED_AT[c.failed_stage] ?? 0, s === "failed" ? "failed" : "blocked", s === "failed" ? "A step failed. Retry it" : "Run cancelled. Resume it");
    default: return at(0, "active", "");
  }
}
function dealPath(c) {
  const p = pathState(c), last = PATH_STAGES.length - 1;
  const fill = p.mode === "done" ? 100 : (p.i / last) * 100;
  return `<div class="path mode-${p.mode}" style="--fill:${fill}%"><div class="path-track"><span class="path-fill anim"></span></div><ol>
    ${PATH_STAGES.map((label, i) => `<li class="${i < p.i || p.mode === "done" ? "done" : i === p.i ? "here" : ""}" style="--i:${i}">
      <span class="node">${i < p.i || p.mode === "done" ? icon("check", "sm") : ""}</span><span class="lbl">${label}</span></li>`).join("")}</ol></div>`;
}
// ---- isometric helpers (3D visuals drawn as SVG so they stay crisp, themeable and cheap to animate)
const ISO = { cx: Math.cos(Math.PI / 6), cy: 0.5 };
const isoPt = (ox, oy) => (x, y, z) => [ox + (x - y) * ISO.cx, oy + (x + y) * ISO.cy - z];
const poly = (pts) => pts.map((p) => p.map((v) => v.toFixed(1)).join(",")).join(" ");
function isoBox(P, x, y, w, d, h) {
  return {
    top: poly([P(x, y, h), P(x + w, y, h), P(x + w, y + d, h), P(x, y + d, h)]),
    front: poly([P(x, y + d, 0), P(x + w, y + d, 0), P(x + w, y + d, h), P(x, y + d, h)]),
    right: poly([P(x + w, y, 0), P(x + w, y + d, 0), P(x + w, y + d, h), P(x + w, y, h)]),
  };
}
const animateOK = () => !reducedMotion() && !document.body.classList.contains("quiet");
function tween(ms, step) {
  if (!animateOK()) { step(1); return; }
  const t0 = performance.now();
  const tick = (t) => { const k = Math.min(1, (t - t0) / ms); step(1 - Math.pow(1 - k, 3)); if (k < 1) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
}

// ICP score (or any 0–100 value) as a ring gauge.
// How well a company fits, as a 3D dial open at the bottom. The arc is the score in the colour of the decision, the
// green zone is where "qualified" starts, and the dots between them are the points still missing.
let ringSeq = 0;
function ring(v, threshold = 65, decision = "") {
  if (v == null) return "";
  const val = Math.max(0, Math.min(100, Math.round(v))), id = `rg${++ringSeq}`;
  const at = (n, r) => { const t = ((135 + 2.7 * n) * Math.PI) / 180; return [(80 + r * Math.cos(t)).toFixed(2), (80 + r * Math.sin(t)).toFixed(2)]; };
  const arc = (from, to, r = 60) => { const [x, y] = at(from, r), [p, q] = at(to, r); return `M${x} ${y}A${r} ${r} 0 ${2.7 * (to - from) > 180 ? 1 : 0} 1 ${p} ${q}`; };
  const [nx1, ny1] = at(threshold, 51), [nx2, ny2] = at(threshold, 69), [kx, ky] = at(val, 60);
  const dots = []; for (let n = val + 5; n < threshold - 2.5; n += 4) { const [x, y] = at(n, 60); dots.push(`<circle cx="${x}" cy="${y}" r="1.9"/>`); }
  return `<div class="dial d-${decision || (val >= threshold ? "qualified" : "needs_review")}" role="img" aria-label="ICP score ${val} out of 100. The pass mark is ${threshold}.">
    <svg viewBox="0 0 160 146" aria-hidden="true"><defs>
        <linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="20" y1="130" x2="140" y2="30"><stop offset="0" class="d1"/><stop offset="1" class="d2"/></linearGradient>
        <radialGradient id="${id}f" cx=".5" cy=".28" r=".8"><stop offset="0" class="f1"/><stop offset="1" class="f2"/></radialGradient></defs>
      <circle class="d-face" cx="80" cy="80" r="46" fill="url(#${id}f)"/>
      <path class="d-track" d="${arc(0, 100)}"/>${threshold < 100 ? `<path class="d-pass" d="${arc(threshold, 100)}"/>` : ""}
      <g class="d-gap">${dots.join("")}</g>
      ${val ? `<path class="d-arc" pathLength="100" stroke="url(#${id})" d="${arc(0, val)}"/><path class="d-shine" d="${arc(0, val, 63.4)}"/>` : ""}
      <line class="d-notch" x1="${nx1}" y1="${ny1}" x2="${nx2}" y2="${ny2}"/><circle class="d-knob" cx="${kx}" cy="${ky}" r="8"/></svg>
    <div class="d-c"><b>${val}</b><span>ICP score</span></div></div>`;
}

// Time left until a call, on flip cards. Only a digit that really changed turns over, so the movement is the clock itself.
function flipClock(host, ms, arrive) {
  const s = Math.floor(ms / 1000), dd = Math.floor(s / 86400), hh = Math.floor(s / 3600) % 24, mm = Math.floor(s / 60) % 60;
  const units = [[dd, "day"], [hh, "hour"], [mm, "min"], [s % 60, "sec"]].slice(dd ? 0 : hh ? 1 : 2);
  const shape = units.map((u) => u[1]).join(), first = host.dataset.shape !== shape, name = ([n, u]) => (u.length > 3 || u === "day") && n !== 1 ? `${u}s` : u;
  if (first) {
    host.dataset.shape = shape; host.setAttribute("role", "timer");
    const card = '<span class="fd"><i class="t"></i><i class="b"></i></span>';
    host.innerHTML = `<span class="fc-h">Starts in</span><span class="fc" aria-hidden="true">${units.map(() => `<span class="fc-u"><span class="fc-d">${card}${card}</span><small></small></span>`).join("")}</span><em class="fc-soon" hidden>Starting soon: read the brief</em>`;
  }
  host.setAttribute("aria-label", `Starts in ${units.map((u) => `${u[0]} ${name(u)}`).join(" ")}`);
  $(".fc-soon", host).hidden = ms >= 900000;
  $$(".fc-u", host).forEach((u, i) => {
    $("small", u).textContent = name(units[i]);
    [...String(units[i][0]).padStart(2, "0")].forEach((ch, k) => {
      const d = $$(".fd", u)[k];
      if (first && arrive && animateOK()) { flipDigit(d, "0"); setTimeout(() => flipDigit(d, ch), 260 + (i * 2 + k) * 80); } else flipDigit(d, ch);
    });
  });
}
function flipDigit(d, ch) {
  const old = d.dataset.v; if (old === ch) return;
  const half = (cls, v) => `<i class="${cls}">${v}</i>`;
  d.dataset.v = ch;
  if (old == null || !animateOK()) { d.innerHTML = half("t", ch) + half("b", ch); return; }
  d.innerHTML = half("t", ch) + half("b", old) + half("lf", old) + half("lb", ch);
  $(".lb", d).onanimationend = () => { if (d.dataset.v === ch) d.innerHTML = half("t", ch) + half("b", ch); };
}

const IST_PARTS = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
const istOf = (iso) => { const p = Object.fromEntries(IST_PARTS.formatToParts(new Date(iso)).map((x) => [x.type, x.value])); return { day: `${p.year}-${p.month}-${p.day}`, min: (+p.hour % 24) * 60 + +p.minute }; };
// Meetings: the next five working days as a readable week grid with depth. Days across, 10:00–18:00 IST down, laid
// out flat so times read like a calendar. A meeting is a raised block, a tentative hold an amber one, busy time sits
// flat in grey, and free slots that pass every rule are dashed outlines you can click to book. The red line is now;
// the hatched band below it is the notice period nobody can book into. A newly booked meeting rises into place.
function mountWeek(host, busy, meetings, free = [], ctx = {}) {
  if (!host) return;
  const days = []; const d = new Date();
  while (days.length < 5) { const k = istOf(d.toISOString()).day; const wd = new Date(`${k}T12:00:00+05:30`).getUTCDay(); if (wd >= 1 && wd <= 5 && !days.includes(k)) days.push(k); d.setTime(d.getTime() + 86400000); }
  const START = 600, END = 1080, SPAN = END - START, today = istOf(new Date().toISOString());
  const hm = (iso) => new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
  const place = (iso, isoEnd) => {
    const a = istOf(iso), b = istOf(isoEnd), col = days.indexOf(a.day);
    if (col < 0 || a.min >= END || b.min <= START) return null;
    const top = (Math.max(START, a.min) - START) / SPAN * 100, h = (Math.min(END, b.min) - Math.max(START, a.min)) / SPAN * 100;
    return { col, style: `top:${top.toFixed(3)}%;height:calc(${h.toFixed(3)}% - 3px)` };
  };
  const cols = days.map(() => []);
  busy.forEach((b, bi) => { const p = place(b.start, b.end); if (p) cols[p.col].push(`<button type="button" class="wk-b wk-busy" style="${p.style}" data-busy="${bi}" aria-label="Busy: ${esc(b.title || "")} ${hm(b.start)} to ${hm(b.end)}"><span>${esc(b.title || "Busy")}</span></button>`); });
  for (const s of free) {
    const e = s.end || new Date(new Date(s.start).getTime() + 1800000).toISOString(), p = place(s.start, e);
    if (p) cols[p.col].push(`<button type="button" class="wk-b wk-free${s.on ? " on" : ""}" style="${p.style}" data-pick="${esc(s.start)}" aria-pressed="${!!s.on}" aria-label="Free: ${esc(s.label || hm(s.start))}" title="Free: ${esc(s.label || hm(s.start))}"><span>${s.on ? "Selected" : hm(s.start)}</span></button>`);
  }
  const nextId = meetings.filter((m) => m.status !== "tentative" && new Date(m.end_utc) > new Date()).sort((a, b) => new Date(a.start_utc) - new Date(b.start_utc))[0]?.id;
  for (const m of meetings) {
    const p = place(m.start_utc, m.end_utc); if (!p) continue;
    const tent = m.status === "tentative", fresh = state.justBooked === m.id;
    cols[p.col].push(`<a class="wk-b ${tent ? "wk-tent" : "wk-meet"}${fresh ? " fresh" : ""}${m.id === nextId ? " next" : ""}" style="${p.style}" href="#/company/${m.company_id}" data-m="${m.id}" aria-haspopup="dialog" title="${tent ? "Tentative" : m.id === nextId ? "Next meeting" : "Meeting"}: ${esc(m.company)} ${hm(m.start_utc)}"><i class="wk-sh"></i><b>${esc(m.company)}</b><span>${hm(m.start_utc)}</span></a>`);
  }
  state.justBooked = null;
  const nowMin = Math.max(START, Math.min(END, today.min)), dayOver = today.min >= END, beforeDay = today.min <= START;
  const nowPct = days.includes(today.day) ? ((nowMin - START) / SPAN * 100).toFixed(2) : null;
  const head = days.map((k) => { const dt = new Date(`${k}T12:00:00+05:30`), isToday = k === today.day;
    return `<button type="button" class="wk-day${isToday ? " today" : ""}" data-daypop="${k}" aria-haspopup="dialog" title="See everything on this day"><span>${dt.toLocaleDateString("en-GB", { weekday: "short", timeZone: "Asia/Kolkata" })}</span><b>${dt.toLocaleDateString("en-GB", { day: "numeric", timeZone: "Asia/Kolkata" })}</b></button>`; }).join("");
  const hours = Array.from({ length: SPAN / 60 + 1 }, (_, i) => i < SPAN / 60
    ? `<button type="button" class="wk-hr" data-hour="${START + i * 60}" style="top:${(i * 60 / SPAN * 100).toFixed(3)}%" aria-haspopup="dialog" aria-label="Everything at ${String(10 + i).padStart(2, "0")}:00 this week">${String(10 + i).padStart(2, "0")}:00</button>`
    : `<span style="top:100%">18:00</span>`).join("");
  // one invisible cell per half hour: the browser's own 3D hit-testing then tells exactly which time was clicked
  const cells = Array.from({ length: SPAN / 30 }, (_, j) => `<i class="wk-cell" data-min="${START + j * 30}" style="top:${(j * 30 / SPAN * 100).toFixed(3)}%;height:${(30 / SPAN * 100).toFixed(3)}%"></i>`).join("");
  const intro = !host.dataset.mounted && !ctx.quiet && !reducedMotion(); host.dataset.mounted = "1";
  host.innerHTML = `<div class="wk3d${intro ? " intro" : ""}" role="group" aria-label="Next five working days: ${plural(meetings.length, "meeting")}, busy time in grey${free.length ? ", free times you can pick as dashed outlines" : ""}">
    <div class="wk-board"><div class="wk-head"><span></span>${head}</div>
      <div class="wk-body"><div class="wk-hours">${hours}</div>${cols.map((c, i) => `<div class="wk-col${days[i] === today.day ? " today" : ""}" style="--i:${i}" data-day="${days[i]}">${cells}${days[i] === today.day && nowPct ? `<i class="wk-past" aria-hidden="true"></i>${dayOver ? '<span class="wk-over" aria-hidden="true">Day over · nothing more can be booked today</span>' : `<span class="wk-soonwrap" aria-hidden="true"><i class="wk-soon" title="Too soon to book: under ${ctx.leadHours ?? 2} h notice"><em>Too soon</em></i></span>`}` : ""}${c.join("")}${days[i] === today.day && nowPct ? `<i class="wk-now${dayOver ? " over" : beforeDay ? " early" : ""}" aria-hidden="true"><b></b><span class="wk-now-l">${dayOver ? "After hours" : beforeDay ? "Before 10:00" : "Now"}</span></i>` : ""}</div>`).join("")}</div></div></div>`;
  const root = $(".wk3d", host), board = $(".wk-board", root);
  $$(".wk-meet, .wk-tent", root).forEach((a) => { const b = $("b", a); if (b && b.scrollWidth > b.clientWidth) a.classList.add("tight"); });
  if (intro) setTimeout(() => root.classList.remove("intro"), 1600); // the arrival is over: hovering answers normally again
  // "now" glides down the day in real time: one linear animation from this minute to 18:00, run by the compositor,
  // so it moves continuously and smoothly; the time already gone in today's column shades behind it
  const now = $(".wk-now", root), past = $(".wk-past", root), soon = $(".wk-soon", root);
  if (now) {
    const H = now.parentElement.clientHeight, startPx = (nowMin - START) / SPAN * H, left = Math.max(1, (END - today.min) * 60000 - new Date().getSeconds() * 1000);
    // the notice rule drawn on the board: the next N hours after now can't be booked
    const notice = Math.max(0, Math.min(END, today.min + (ctx.leadHours ?? 2) * 60) - nowMin);
    if (soon) { soon.style.height = `${notice / SPAN * H}px`; soon.hidden = !notice;
      // the words sit in the largest open part of the band, never under a call or the red line; with no room, only the stripes show
      const from = startPx, to = startPx + notice / SPAN * H; let at = from + 6, best = [0, 0];
      const taken = $$(".wk-busy, .wk-meet, .wk-tent", now.parentElement).map((b) => [b.offsetTop, b.offsetTop + b.offsetHeight]).sort((x, y) => x[0] - y[0]);
      for (const [t, b] of [...taken, [to, to]]) { const gap = Math.min(t, to) - at; if (gap > best[1]) best = [at, gap]; at = Math.max(at, b); }
      soon.classList.toggle("thin", best[1] < 22); const em = $("em", soon); if (em) em.style.marginTop = `${best[0] - from + Math.max(2, (best[1] - 18) / 2)}px`; }
    now.style.transform = `translateY(${startPx}px)`; past.style.transform = `scaleY(${startPx / H})`;
    if (soon) soon.style.transform = `translateY(${startPx}px)`;
    if (!reducedMotion() && !dayOver && !beforeDay) {
      now.animate([{ transform: `translateY(${startPx}px)` }, { transform: `translateY(${H}px)` }], { duration: left, easing: "linear", fill: "forwards" });
      past.animate([{ transform: `scaleY(${startPx / H})` }, { transform: "scaleY(1)" }], { duration: left, easing: "linear", fill: "forwards" });
      soon?.animate([{ transform: `translateY(${startPx}px)` }, { transform: `translateY(${H}px)` }], { duration: left, easing: "linear", fill: "forwards" });
    }
  }
  // Clicking anything opens a popup with its details and what you can do there.
  const dayName = (k) => new Date(`${k}T12:00:00+05:30`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
  const t2 = (min) => `${String(Math.floor(min / 60)).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`;
  const isoAt = (day, min) => `${day}T${t2(min)}:00+05:30`;
  const overlaps = (day, a, b) => (x) => { const s1 = istOf(x.start || x.start_utc), e1 = istOf(x.end || x.end_utc); return s1.day === day && s1.min < b && e1.min > a; };
  const mins = (x) => Math.round((new Date(x.end_utc || x.end) - new Date(x.start_utc || x.start)) / 6e4), long = (n) => n % 60 ? (n > 60 ? `${Math.floor(n / 60)} h ${n % 60} min` : `${n} min`) : `${n / 60} hour${n > 60 ? "s" : ""}`;
  const row = (tag, attrs, cls, x, ic, name, line) => `<${tag} class="ag ${cls}"${attrs}><span class="ag-t"><b>${hm(x.start_utc || x.start)}</b><small>${hm(x.end_utc || x.end)}</small></span><span class="ag-b">${icon(ic, "sm")}<span><b>${name}</b><small>${line}</small></span>${tag === "button" ? icon("chevron", "sm") : ""}</span></${tag}>`;
  const rowMeeting = (m) => row("button", ` type="button" data-open-m="${m.id}"`, m.status === "tentative" ? "tent" : "meet", m, "user", esc(m.company), `${m.status === "tentative" ? "Tentative call" : "Intro call"}, ${long(mins(m))}`);
  const rowBusy = (b) => row("div", "", "busy", b, "calendar", esc(b.title || "Busy"), `On your calendar, ${long(mins(b))}`);
  // the same calendar page as the call cards, so a date looks like a date everywhere
  const datePage = (k) => { const f = (o) => new Date(`${k}T12:00:00+05:30`).toLocaleDateString("en-GB", { ...o, timeZone: "Asia/Kolkata" }); return `<span class="calp" aria-hidden="true"><i>${f({ month: "short" })}</i><b>${f({ day: "numeric" })}</b><small>${f({ weekday: "short" })}</small></span>`; };
  const bookBlock = (startIso) => {
    const co = ctx.company?.();
    if (!co) return `<p class="wp-note">Meetings can be booked once you have contacted a prospect.</p>`;
    return `<div class="wp-check" data-check="${esc(startIso)}"><span class="spinner"></span> Checking this time for ${esc(co.name)}</div>`;
  };
  const runCheck = async (pop) => {
    const box = $("[data-check]", pop); if (!box) return;
    const start = box.dataset.check, co = ctx.company?.();
    try {
      const res = await api("POST", "/api/meetings/validate", { start, company_id: co.id });
      if (!pop.isConnected) return;
      box.outerHTML = res.valid
        ? `<div class="wp-ok">${icon("check", "sm")}<span>Free, and it follows every scheduling rule.</span></div><div class="wp-actions"><button class="btn primary big3d" data-book="${esc(start)}">${icon("calendar", "sm")}Book with ${esc(co.name)}</button></div>`
        : `<div class="wp-bad">${icon("alert", "sm")}<div><b>Can't be booked:</b><ul>${res.violations.map((v) => `<li>${esc(v)}</li>`).join("")}</ul></div></div>`;
      $("[data-book]", pop)?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => { await ctx.book(start); closeWeekPop(); }));
    } catch (err) { if (pop.isConnected) box.outerHTML = `<div class="wp-bad">${icon("alert", "sm")}<span>${esc(err.message)}</span></div>`; }
  };
  const meetingPop = (m) => openWeekPop(root, `
      <div class="wp-head">${datePage(istOf(m.start_utc).day)}<div><h4>${esc(m.company)}</h4><p>${esc(dayName(istOf(m.start_utc).day))} · ${hm(m.start_utc)}–${hm(m.end_utc)} IST</p></div></div>
      <dl class="wp-dl">${m.contact_name ? `<dt>With</dt><dd>${esc(m.contact_name)}${m.contact_title ? `, ${esc(m.contact_title)}` : ""}</dd>` : ""}
        <dt>Status</dt><dd>${m.status === "tentative" ? "Tentative: waiting for the prospect to confirm" : "Confirmed"}</dd>
        <dt>Calendar</dt><dd>${m.simulated ? "Demo calendar (simulated; no real invite was sent)" : "Google Calendar"}</dd>
        <dt>Your time</dt><dd>${esc(new Date(m.start_utc).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" }))} (your timezone)</dd></dl>
      <div class="wp-actions"><a class="btn k3 primary" href="#/company/${m.company_id}">Open company</a>${$(`[data-resched="${m.id}"]`) ? `<button class="btn k3" data-act="resched" data-id="${m.id}">Reschedule</button><button class="btn k3 danger" data-act="cancel" data-id="${m.id}">Cancel call</button>` : ""}</div>`);
  const cellPop = (day, min) => {
    const a = min, b = min + 30, here = [...meetings.filter(overlaps(day, a, b)).map(rowMeeting), ...busy.filter(overlaps(day, a, b)).map(rowBusy)];
    openWeekPop(root, `<div class="wp-head">${datePage(day)}<div><h4>${esc(dayName(day))}</h4><p>${t2(a)}–${t2(b)} IST · 30 min</p></div></div>
      ${here.length ? `<div class="wp-list">${here.join("")}</div>` : `<p class="wp-note">Nothing is scheduled at this time.</p>`}${bookBlock(isoAt(day, a))}`, runCheck);
  };
  const hourPop = (min) => {
    const rows = days.map((k) => { const items = [...meetings.filter(overlaps(k, min, min + 60)).map(rowMeeting), ...busy.filter(overlaps(k, min, min + 60)).map(rowBusy)];
      return `<div class="wp-day"><span class="wp-dk">${esc(new Date(`${k}T12:00:00+05:30`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", timeZone: "Asia/Kolkata" }))}</span>${items.join("") || '<span class="wp-free">Free</span>'}</div>`; }).join("");
    openWeekPop(root, `<div class="wp-head"><i class="wp-dot slot"></i><div><h4>${t2(min)}–${t2(min + 60)} this week</h4><p>Everything booked in this hour, day by day</p></div></div><div class="wp-week">${rows}</div>`);
  };
  // a whole day: what is on it, in order, and every time that can still be booked
  const dayPop = (day) => {
    const on = (x) => istOf(x.start_utc || x.start).day === day, at = (x) => +new Date(x.start_utc || x.start);
    const ms = meetings.filter(on), items = [...ms.map((x) => [at(x), rowMeeting(x)]), ...busy.filter(on).map((x) => [at(x), rowBusy(x)])].sort((x, y) => x[0] - y[0]);
    const open = ctx.freeDays?.()?.find((x) => x.day === day)?.times;
    const others = busy.filter(on), pct = (min) => (Math.max(START, Math.min(END, min)) - START) / SPAN * 100;
    const seg = (s, e2, cls, n, extra = "") => { const l = pct(s), w = pct(e2) - l; return w > 0 ? `<i class="dt-s ${cls}" style="left:${l}%;width:${w}%;--n:${n}"${extra}></i>` : ""; };
    const bar = [...(open || []).map((t, n) => { const s = istOf(t.start).min; return seg(s, s + 30, "free", n, ` data-f="${esc(t.start)}"`); }), ...others.map((x, n) => seg(istOf(x.start).min, istOf(x.end).min, "busy", n)), ...ms.map((x, n) => seg(istOf(x.start_utc).min, istOf(x.end_utc).min, x.status === "tentative" ? "tent" : "meet", n))].join("");
    const hours = []; for (let h = START; h <= END; h += 120) hours.push(`<span style="left:${pct(h)}%">${t2(h)}</span>`);
    const chip = (cls, n, word) => `<span class="dc ${cls}"><i></i><b>${n}</b>${word}</span>`;
    const part = (label, xs) => xs.length ? `<div class="wp-part"><span>${label}</span><div class="wp-times">${xs.map((t) => `<button type="button" class="key" data-free="${esc(t.start)}">${esc(t.time)}</button>`).join("")}</div></div>` : "";
    const full = (o) => new Date(`${day}T12:00:00+05:30`).toLocaleDateString("en-GB", { ...o, timeZone: "Asia/Kolkata" });
    openWeekPop(root, `<div class="wp-head">${datePage(day)}<div><h4>${full({ weekday: "long" })}, ${full({ day: "numeric", month: "long" })}</h4>
        <p class="dcs">${chip("meet", ms.length, ms.length === 1 ? "call" : "calls")}${others.length ? chip("busy", others.length, "busy") : ""}${open ? chip("free", open.length, open.length === 1 ? "free time" : "free times") : ""}</p></div></div>
      <div class="dt" aria-hidden="true"><div class="dt-r">${bar}</div><div class="dt-h">${hours.join("")}</div></div>
      ${items.length ? `<div class="wp-h">Your day</div><div class="wp-list">${items.map((x) => x[1]).join("")}</div>` : '<p class="wp-note">Nothing on your calendar this day.</p>'}
      ${open ? (open.length ? `<div class="wp-h">Free to book<small>30 minutes each, IST</small></div>${part("Morning", open.filter((t) => istOf(t.start).min < 720))}${part("Afternoon", open.filter((t) => istOf(t.start).min >= 720))}` : '<p class="wp-note">No time left on this day that follows your rules.</p>') : ""}`,
      (pop) => { $$("[data-free]", pop).forEach((b) => { const s = $$("[data-f]", pop).find((x) => x.dataset.f === b.dataset.free), lit = (v) => () => s?.classList.toggle("lit", v);
        b.onmouseenter = b.onfocus = lit(true); b.onmouseleave = b.onblur = lit(false); b.onclick = () => { const t = istOf(b.dataset.free); cellPop(t.day, t.min); }; }); });
  };
  root.addEventListener("click", (e) => {
    const m = e.target.closest("[data-m]"), bz = e.target.closest("[data-busy]"), fr = e.target.closest("[data-pick]"), hr = e.target.closest("[data-hour]"), col = e.target.closest(".wk-col");
    if (m) { e.preventDefault(); return meetingPop(meetings.find((x) => x.id === +m.dataset.m)); }
    if (bz) { const b = busy[+bz.dataset.busy], k = istOf(b.start).day;
      return openWeekPop(root, `<div class="wp-head">${datePage(k)}<div><h4>${esc(b.title || "Busy")}</h4><p>${esc(dayName(k))} · ${hm(b.start)}–${hm(b.end)} IST</p></div></div><p class="wp-note">This time is taken on your calendar, so the agent never offers it to prospects.</p>`); }
    if (fr) { const slot = free.find((x) => x.start === fr.dataset.pick) || { start: fr.dataset.pick }, k = istOf(slot.start).day;
      root.dispatchEvent(new CustomEvent("select", { detail: slot.start }));
      return openWeekPop(root, `<div class="wp-head">${datePage(k)}<div><h4>Free: ${esc(dayName(k))}</h4><p>${hm(slot.start)} IST · 30 min</p></div></div>${bookBlock(slot.start)}`, runCheck); }
    const dh = e.target.closest("[data-daypop]"); if (dh) return dayPop(dh.dataset.daypop);
    if (hr) return hourPop(+hr.dataset.hour);
    const cell = e.target.closest("[data-min]");
    if (col && cell) return cellPop(col.dataset.day, +cell.dataset.min);
  });
}

// One small popup at a time, opened where you clicked. Esc, a click outside or opening another closes it; focus moves
// into it and returns to what you clicked. It grows from the click point (origin-aware), quickly.
let weekPop = null;
function closeWeekPop(returnFocus = true) {
  if (!weekPop) return;
  const { el, back, off } = weekPop; weekPop = null; off();
  el.classList.add("out"); setTimeout(() => el.remove(), reducedMotion() ? 0 : 140);
  if (returnFocus && back?.isConnected) back.focus({ preventScroll: true });
}
function openWeekPop(root, html, onOpen) {
  closeWeekPop(false);
  const back = document.activeElement, ev = window.event, el = document.createElement("div");
  el.className = "wk-pop"; el.setAttribute("role", "dialog"); el.setAttribute("aria-modal", "false");
  el.innerHTML = `<button class="wp-x" type="button" aria-label="Close">${icon("x", "sm")}</button>${html}`;
  document.body.appendChild(el); if ($(".dt", el)) el.classList.add("day");
  const ar = (ev && ev.clientX != null && ev.detail) ? { x: ev.clientX, y: ev.clientY } : (() => { const r = (back || root).getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })();
  const w = el.offsetWidth, h = el.offsetHeight, pad = 12;
  let x = ar.x + 14, y = ar.y - 20;
  if (x + w > innerWidth - pad) x = ar.x - w - 14;
  x = Math.max(pad, x); y = Math.max(pad, Math.min(y, innerHeight - h - pad));
  el.style.left = `${x}px`; el.style.top = `${y}px`;
  el.style.transformOrigin = `${ar.x - x}px ${ar.y - y}px`;
  requestAnimationFrame(() => el.classList.add("in"));
  const onDoc = (e) => { if (!el.contains(e.target) && !e.target.closest?.(".wk3d")) closeWeekPop(false); };
  const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); closeWeekPop(); } };
  const onScroll = () => closeWeekPop(false);
  document.addEventListener("pointerdown", onDoc, true); document.addEventListener("keydown", onKey);
  addEventListener("scroll", onScroll, { passive: true, once: true }); addEventListener("hashchange", onScroll, { once: true });
  weekPop = { el, back, off: () => { document.removeEventListener("pointerdown", onDoc, true); document.removeEventListener("keydown", onKey); removeEventListener("scroll", onScroll); } };
  $(".wp-x", el).onclick = () => closeWeekPop();
  // reschedule / cancel reuse the buttons in the meeting list below, so they behave exactly the same
  el.querySelectorAll("[data-act]").forEach((b) => b.onclick = () => { const t = $(`[data-${b.dataset.act === "resched" ? "resched" : "cancelm"}="${b.dataset.id}"]`); closeWeekPop(false); t?.click(); });
  el.querySelectorAll("[data-open-m]").forEach((b) => b.onclick = () => { const a = root.querySelector(`[data-m="${b.dataset.openM}"]`); a?.click(); });
  setTimeout(() => ($("button:not(.wp-x), a", el) || $(".wp-x", el))?.focus({ preventScroll: true }), 20);
  if (onOpen) onOpen(el);
}

// "How Sprinto works" and the booked moment are drawn by particles.js.

// A meeting is booked: the moment the whole product works toward, and a rare one, so it gets one expressive beat.
// The calendar forms out of particles with the company and time under it, then the card leaves by itself.
function celebrateBooking({ company, start, meetingId, simulated, note = "" }) {
  $$(".booked-moment").forEach((x) => x.remove());
  const el = document.createElement("div");
  el.className = "booked-moment"; el.setAttribute("role", "status");
  el.innerHTML = `<div class="bm-card"><canvas class="bm-cv" aria-hidden="true"></canvas>
    <div class="bm-k">${esc(note || "Intro call booked")}</div><div class="bm-co">${esc(company)}</div>
    <div class="bm-when">${esc(fmtIST(start))} · 30 min${simulated ? " · demo calendar" : ""}</div>
    <div class="bm-act">${meetingId ? `<a class="btn sm primary" href="#/meetings" data-bm-brief="${meetingId}">Prep brief</a>` : ""}<button class="btn sm" type="button" data-bm-x>Done</button></div></div>`;
  document.body.appendChild(el);
  const shape = dotStage($(".bm-cv", el), { n: matchMedia("(max-width: 760px)").matches ? 8000 : 12000, moment: true }); shape.show("meet");
  let timer = setTimeout(() => close(), 5200);
  const close = () => { clearTimeout(timer); shape.stop(); el.classList.add("out"); setTimeout(() => el.remove(), reducedMotion() ? 0 : 220); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  el.addEventListener("mouseenter", () => clearTimeout(timer)); el.addEventListener("mouseleave", () => { timer = setTimeout(close, 2500); });
  $("[data-bm-x]", el).onclick = close;
  $("[data-bm-brief]", el)?.addEventListener("click", (e) => { e.preventDefault(); close(); location.hash = "#/meetings";
    setTimeout(() => $(`[data-brief="${meetingId}"]`)?.click(), 700); });
}

// Finding companies, as the funnel it is. Every dot is one headline (up to 900 of them, then each stands for a few):
// they pour into the top, the ones with no confirmed company slip out under the first layer, the ones that don't fit
// slip out under the second, and what comes out at the bottom are your companies, by name. The number on each layer
// counts up as the dots pass through it. During a search it follows the live numbers.
const FUNNEL = [[40, 160, 118, 112], [136, 104, 204, 70], [222, 62, 286, 42]]; // top y, top radius, bottom y, bottom radius
function mountFinderSky(host) {
  const RY = 0.15, back = ([y, r], i) => `<g class="t${i}"><ellipse class="fu-top" cx="180" cy="${y}" rx="${r}" ry="${r * RY}"/><ellipse class="fu-in" cx="180" cy="${y + 2}" rx="${r - 7}" ry="${r * RY - 2.6}"/></g>`;
  const front = ([y1, r1, y2, r2], i) => { const d = `M${180 - r1} ${y1}A${r1} ${r1 * RY} 0 0 0 ${180 + r1} ${y1}L${180 + r2} ${y2}A${r2} ${r2 * RY} 0 0 1 ${180 - r2} ${y2}Z`;
    return `<g class="t${i}"><path class="fu-side" d="${d}"/><path class="fu-lit" d="${d}"/><text x="180" y="${(y1 + y2) / 2 + r1 * 0.075 + 11}" class="fu-n">0</text></g>`; };
  host.innerHTML = `<div class="fu-h"><h3></h3><button type="button" class="btn sm" data-again>${icon("play", "sm")}Watch again</button></div>
    <div class="fu"><div class="fu-v" aria-hidden="true"><svg viewBox="0 0 360 330"><defs><linearGradient id="fu-l"><stop offset="0" class="l0"/><stop offset=".2" class="l1"/><stop offset=".45" class="l2"/><stop offset="1" class="l3"/></linearGradient></defs>
      <ellipse class="fu-sh" cx="180" cy="318" rx="62" ry="7"/>${[2, 1, 0].map((i) => back(FUNNEL[i], i)).join("")}</svg><canvas></canvas><svg viewBox="0 0 360 330">${[2, 1, 0].map((i) => front(FUNNEL[i], i)).join("")}</svg></div>
    <ol class="fu-l">${[0, 1, 2].map((i) => `<li class="t${i}"><b></b><span></span><small></small></li>`).join("")}</ol></div>
    <div class="fu-out"></div>`;
  const cv = $("canvas", host), g = cv.getContext("2d"), nums = [0, 1, 2].map((i) => $(`.t${i} .fu-n`, host)), rows = $$(".fu-l li", host);
  let live = false, tgt = [0, 0, 0], shown = [0, 0, 0], from = [0, 0, 0], at0 = 0, span = 0, dots = [], pour = 0, total = 0, clock = 0, raf = 0, last = 0, played = false, seen = false, settle = 0, cos = [], outKey = "";
  const DELAY = [0, 1.15, 2.2]; // how long a dot takes to reach each layer
  const rnd = (i, k) => { const x = Math.sin(i * 91.7 + k * 47.3) * 43758.5453; return x - Math.floor(x); };
  const width = (y) => (y < 118 ? 150 - (y - 40) * 0.6 : y < 204 ? 96 - (y - 136) * 0.5 : 54 - (y - 222) * 0.27);
  // fate of dot i out of `of`: spread evenly, so the mix looks right at any moment, not only at the end
  const fate = (i, of) => { const hit = (n) => of && Math.floor(((i + 1) * n) / of) > Math.floor((i * n) / of); return hit(tgt[2]) ? 2 : hit(tgt[1]) ? 1 : 0; };
  const put = () => nums.forEach((el, i) => { const v = String(Math.round(shown[i])); if (el.textContent !== v) { el.textContent = v; rows[i].firstChild.textContent = v; } });
  // each company lands in its place at the moment the counter reaches it
  const land = () => { const got = tgt[2] ? (shown[2] / tgt[2]) * cos.length : 0; $$(".fu-co", host).forEach((el, i) => el.classList.toggle("in", got >= i + 0.5)); };
  const frame = (now) => {
    raf = 0; if (!host.isConnected) return;
    const gap = (last ? now - last : 16) / 1000, dt = Math.min(0.048, gap); last = now; clock += gap; // the count keeps real time, even when few frames are drawn
    const css = getComputedStyle(host), col = [0, 1, 2].map((i) => css.getPropertyValue(`--fd${i}`)), out = css.getPropertyValue("--fu-out");
    const dpr = Math.min(2, devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight, s = w / 360;
    if (cv.width !== Math.round(w * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    g.setTransform(dpr * s, 0, 0, dpr * s, 0, 0); g.clearRect(0, 0, 360, 330);
    for (let i = 0; i < 3; i++) { const t = Math.max(0, Math.min(1, (clock - at0 - (live ? 0 : DELAY[i])) / span)); shown[i] = from[i] + (tgt[i] - from[i]) * t; }
    put(); land();
    // the pour, then a light trickle in the same proportions so the picture stays alive without changing the numbers
    const before = Math.floor(pour); pour += pour < total ? Math.min(total - pour + 1, gap * (total / span)) : dt * 14;
    const all = Math.max(1, Math.min(900, tgt[0]));
    for (let i = before; i < Math.floor(pour); i++) dots.push({ y: 6 - rnd(i, 4) * 10, a: rnd(i, 1) * 6.28, r: 0.2 + rnd(i, 2) * 0.7, z: fate(i % all, all), side: rnd(i, 3) > 0.5 ? 1 : -1, o: 0 });
    for (const d of dots) {
      const leave = d.z === 0 ? 126 : d.z === 1 ? 212 : 999;
      let x, y, c, al = 1;
      if (d.y < leave) { d.y += dt * (78 + d.y * 0.18); d.a += dt * (2 + d.y / 80); const q = Math.max(6, width(Math.max(40, d.y))) * d.r; x = 180 + Math.cos(d.a) * q; y = d.y + Math.sin(d.a) * q * RY; d.x = x; c = d.y > 212 ? col[2] : d.y > 126 ? col[1] : col[0]; if (d.y > 300) { al = Math.max(0, 1 - (d.y - 300) / 20); if (al <= 0) d.dead = 1; } }
      else { d.o += dt; const e = d.o; x = d.x + d.side * e * 150; y = leave + e * 10 + e * e * 70; c = out; al = Math.max(0, 0.85 - e); if (al <= 0) d.dead = 1; }
      g.globalAlpha = al; g.fillStyle = c; g.beginPath(); g.arc(x, y, d.z === 2 ? 4 : 2.3, 0, 6.29); g.fill();
    }
    g.globalAlpha = 1; dots = dots.filter((d) => !d.dead);
    if (seen && !document.hidden) raf = requestAnimationFrame(frame);
  };
  const kick = () => { if (!raf && seen && !document.hidden && !reducedMotion()) { last = 0; raf = requestAnimationFrame(frame); } };
  const play = () => {
    if (reducedMotion()) { shown = [...tgt]; put(); land(); return; }
    dots = []; pour = 0; clock = 0; at0 = 0; from = [0, 0, 0]; span = Math.max(1.6, Math.min(5, tgt[0] / 110)); total = Math.min(900, tgt[0]);
    shown = [0, 0, 0]; put(); land(); clearTimeout(settle);
    // if the browser stops drawing part way, the final numbers still arrive
    settle = setTimeout(() => { if (live || !host.isConnected) return; clock = Math.max(clock, DELAY[2] + span); shown = [...tgt]; put(); land(); }, (DELAY[2] + span + 0.5) * 1000);
    kick();
  };
  new IntersectionObserver((en) => { seen = en[0].isIntersecting; if (seen && !played && tgt[0] && !live) { played = true; play(); } else kick(); }, { threshold: 0.2 }).observe(host);
  document.addEventListener("visibilitychange", kick);
  $("[data-again]", host).onclick = play;
  const say = (i, t, s) => { rows[i].children[1].textContent = t; rows[i].children[2].textContent = s; };
  return {
    update({ read, matched, qualified, sorting, live: on, companies = [] }) {
      if (!host.isConnected) return;
      const next = [read, matched, qualified], moved = next.some((v, i) => v !== tgt[i]), ended = live && !on;
      live = on; host.classList.toggle("live", on); cos = companies;
      $(".fu-h h3", host).textContent = on ? "Searching now: reading the news for companies that fit you" : qualified ? `${plural(read, "headline")} in, ${plural(qualified, "company")} out` : `${plural(read, "headline")} in, none fit this time`;
      say(0, "Headlines read", on && !sorting ? "Looking for the company behind each one" : `${Math.max(0, read - matched)} named no company we could confirm`);
      say(1, "Real companies", on ? "Checking each one against your rules" : `${Math.max(0, matched - qualified)} were not a clear fit, or already yours`);
      say(2, "Fit your rules", on ? "Added here as soon as they pass" : qualified ? `1 in every ${Math.round(read / qualified)} headlines` : "Try again later for fresh headlines");
      const key = cos.map((c) => c.id).join();
      if (key !== outKey) { outKey = key; $(".fu-out", host).innerHTML = cos.length ? `<p>${on ? "Found so far" : "Your companies from this search"}</p><div>${cos.map((c, i) => `<a class="fu-co" style="--i:${i}" href="#/company/${c.id}">${face({ name: c.name })}<span>${esc(c.name)}</span></a>`).join("")}</div>` : ""; }
      if (moved) { from = [...shown]; tgt = next; at0 = clock; span = 0.9; }
      if (on) { played = true; kick(); if (reducedMotion()) { shown = [...tgt]; put(); land(); } }
      else if (seen && !played && read) { played = true; play(); }
      else if (reducedMotion() || ended) { if (reducedMotion()) { shown = [...tgt]; put(); land(); } }
    },
  };
}

async function openStory() {
  let m = state.overviewMetrics;
  try { m = (await api("GET", "/api/overview")).metrics; state.overviewMetrics = m; } catch { /* keep the last numbers */ }
  m = m || {};
  const counts = { found: m.discovered || 0, fit: m.qualified || 0, email: (m.awaiting_approval || 0) + (m.sent || 0), reply: m.replied_companies || 0, meet: m.meeting_companies || 0 };
  modal({ title: "How Sprinto works", ic: "robot", desc: "Your pipeline so far, stage by stage. Click a dot to jump to a stage.", wide: true, confirm: "", cancel: "Close",
    body: '<div class="story in-modal" id="story-modal"></div>', onOpen: (ov) => mountStory($("#story-modal", ov), counts) });
}

document.addEventListener("click", (e) => { if (e.target.closest("[data-story]")) openStory(); });

// Overview: the funnel — one amber tower per stage, height = count.
// Overview: the company flow, drawn as a Sankey. Each stage is a column whose height is how many companies got that
// far; curved ribbons carry the ones that moved on, and a grey ribbon falls from a stage to the companies that stopped
// there (not a fit, opted out). Every company is a dot parked at its furthest stage (point at it for its name, click
// to open it); drafts waiting for you queue in amber at the gate before "Emailed".
// The lights are the only ambient motion, and each one means something: it follows the path a company takes and, at
// every stage, carries on, rests (work in progress), queues at your gate, or falls away, in exactly the proportions
// of your real pipeline. One reveal plays the first time the chart is seen; with reduced motion it is a still chart.
const FLOW_STAGES = [["Found", "#/pipeline", "company"], ["Fit checked", "#/pipeline?sort=score", "target"], ["Emailed", "#/inbox", "send"], ["Replied", "#/inbox?f=all", "reply"], ["Meeting booked", "#/meetings", "calendar"]];
function mountFlow(host, flow, m) {
  if (!host) return;
  const K = FLOW_STAGES.length;
  const n = FLOW_STAGES.map((_, i) => flow.filter((c) => c.stage >= i).length);
  const gone = FLOW_STAGES.map((_, i) => flow.filter((c) => c.dropped && c.stage === i).length);
  const gateCos = flow.filter((c) => !c.dropped && c.waiting && c.stage <= 1);
  const waitN = gateCos.length, replies = m.pending_replies || 0, stopped = gone.reduce((a, b) => a + b, 0);
  const rate = n.map((v, i) => (i && n[i - 1] ? Math.round((100 * v) / n[i - 1]) : null));
  const real = rate.filter((r, i) => r != null && i);
  const worst = real.length > 1 && Math.min(...real) < 100 ? rate.indexOf(Math.min(...real)) : -1;
  const today = new Date().toLocaleDateString("en-CA"); // your local date, so "once a day" follows your day
  let asm = false;
  try { asm = !reducedMotion() && n[0] > 0 && localStorage.getItem("sprinto.flowAssembled") !== today; if (asm) localStorage.setItem("sprinto.flowAssembled", today); } catch { asm = false; }
  const intro = !asm && !state.flowSeen && !reducedMotion(); state.flowSeen = true;
  const say = !n[0] ? "" : waitN && (n[2] < waitN || worst === 2)
    ? `<b>${plural(waitN, "draft")} ${waitN === 1 ? "is" : "are"} waiting for you.</b> That is what holds companies before "Emailed": approve them to move ${waitN === 1 ? "it" : "them"} on. <a class="link" href="#/approvals">Review drafts</a>`
    : replies ? `<b>${plural(replies, "prospect")} replied and ${replies === 1 ? "is" : "are"} waiting for your answer.</b> <a class="link" href="#/approvals?kind=reply">Answer now</a>`
    : worst > 0 ? `Most companies stop before <b>${FLOW_STAGES[worst][0]}</b> (${rate[worst]}% get there).` : `Nothing is waiting on you. The agents keep companies moving.`;
  const story = n[0] ? `Of <b>${n[0]}</b> companies found, <b>${n[1]}</b> fit your ICP, <b>${n[2]}</b> were emailed, <b>${n[3]}</b> replied and <b>${n[4]}</b> booked a meeting.` : "";
  host.innerHTML = `${n[0] ? `<p class="flow-say">${story} ${say}</p>` : ""}<ol class="flow-cols${intro ? " intro" : ""}${asm ? " waiting" : ""}">${FLOW_STAGES.map(([label, href, ic], i) => `<li class="${i === worst ? "worst" : ""}" style="--i:${i}"><a href="${href}">${pic(ic)}<b>${n[i]}</b><span>${label}</span></a>${rate[i] != null ? `<em title="${rate[i]}% of the step before go on to this one">${rate[i]}%${i === worst ? '<i>biggest drop</i>' : ""}</em>` : ""}</li>`).join("")}</ol>
    <div class="flow-stage${asm ? " assembling" : ""}"><canvas class="flow-cv" role="img" aria-label="${esc(`Company flow: ${FLOW_STAGES.map(([l], i) => `${l} ${n[i]}`).join(", ")}${stopped ? `; ${stopped} stopped` : ""}${waitN ? `; ${waitN} waiting for your approval` : ""}`)}"></canvas>
      ${waitN ? `<a class="flow-gate g-send" href="#/approvals"><b>${waitN}</b> waiting for you</a>` : ""}
      ${replies ? `<a class="flow-gate g-reply" href="#/approvals?kind=reply"><b>${replies}</b> ${replies === 1 ? "reply" : "replies"} to answer</a>` : ""}
      <div class="flow-tip" role="tooltip" hidden></div></div>
    <div class="flow-key small"><span><i class="fk live"></i>A company, at its furthest stage</span>${waitN || replies ? '<span><i class="fk wait"></i>Waiting for you</span>' : ""}${stopped ? `<span><i class="fk gone"></i>${plural(stopped, "company")} stopped (not a fit, or opted out)</span>` : ""}
      ${n[0] ? '<span class="fk-streak-l"><i class="fk light"></i>The moving lights show how companies travel, at your real rates</span>' : ""}</div>`;
  const cv = $(".flow-cv", host), g = cv.getContext("2d"), tip = $(".flow-tip", host), stage = $(".flow-stage", host);
  const dpr = Math.min(2, window.devicePixelRatio || 1), still = () => reducedMotion();
  const NW = 8;
  let W = 0, H = 0, X = [], top = [], hgt = [], cy = 0, unit = 0, gateX = 0, gateSpan = [0, 0], raf = 0, visible = false, hover = null, last = 0, slow = 0, frames = 0, pal = null;
  let t0 = performance.now(), seen = false; // the opening starts when the chart is first on screen
  // a stable pseudo-random number per company, so dots keep their place between refreshes
  const rnd = (id, k) => { const x = Math.sin(id * 12.9898 + k * 78.233) * 43758.5453; return x - Math.floor(x); };
  const ease = { out3: (t) => 1 - (1 - t) ** 3, io3: (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2), ioSine: (t) => -(Math.cos(Math.PI * t) - 1) / 2, in2: (t) => t * t };
  const cub = (a, b, c, d, t) => { const u = 1 - t; return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d; };
  const readPal = () => {
    const css = (v, f) => getComputedStyle(document.documentElement).getPropertyValue(v).trim() || f;
    const dark = document.documentElement.dataset.theme === "dark";
    pal = { dark, acc: css(dark ? "--accent-line" : "--accent", dark ? "#5c96fa" : "#0a6fb5"), amber: css("--amber", "#e0a106"), grey: css("--text-3", "#7a8699"), text: css("--text-2", "#42506a"), surface: css("--surface", dark ? "#0d1626" : "#fff") };
  };
  // ---- layout: stage columns line up with the labels above (the five equal grid columns)
  const ribbon = (i) => { // the band of companies that moved on from stage i to i+1
    const x0 = X[i] + NW / 2, x1 = X[i + 1] - NW / 2, h = hgt[i + 1];
    return { x0, x1, xm: (x0 + x1) / 2, s: top[i], t: top[i + 1], h };
  };
  const at = (r, t, lane) => ({ x: cub(r.x0, r.xm, r.xm, r.x1, t), y: cub(r.s, r.s, r.t, r.t, t) + lane * r.h });
  const tAtX = (r, x) => { let a = 0, b = 1; for (let k = 0; k < 18; k++) { const mid = (a + b) / 2; if (cub(r.x0, r.xm, r.xm, r.x1, mid) < x) a = mid; else b = mid; } return (a + b) / 2; };
  const dropPath = (i) => { const gh = Math.max(2, gone[i] * unit), y = top[i] + hgt[i] - gh / 2, gap = (X[1] - X[0]);
    return { x0: X[i] + NW / 2, y0: y, x1: X[i] + gap * 0.34, y1: H - 16, w: gh }; };
  const dropAt = (d, t) => ({ x: cub(d.x0, d.x0 + (d.x1 - d.x0) * 0.75, d.x1, d.x1, t), y: cub(d.y0, d.y0, d.y1 - 40, d.y1, t) });
  const dots = [];
  const place = () => {
    X = FLOW_STAGES.map((_, i) => (W * (2 * i + 1)) / 10);
    const bandMax = Math.min(H * 0.5, 132);
    unit = bandMax / Math.max(1, n[0]); cy = 22 + bandMax / 2;
    hgt = n.map((v) => (v ? Math.max(4, v * unit) : 0)); top = hgt.map((h) => cy - h / 2);
    gateX = X[1] + (X[2] - X[1]) * 0.6;
    if (n[2]) { const r = ribbon(1), t = tAtX(r, gateX), a = at(r, t, 0), b = at(r, t, 1); gateSpan = [a.y, b.y]; }
    else gateSpan = [top[1] + 2, top[1] + Math.max(10, hgt[1] * 0.4)];
    // dots: parked just before their stage column (they have arrived there); the gate queue stands before the gate
    dots.length = 0;
    const cluster = (list, xRight, yMid, maxW, maxH, cls) => {
      const rows = Math.max(1, Math.min(list.length, Math.floor(Math.max(14, maxH) / 7)));
      const cols = Math.ceil(list.length / rows), sp = Math.max(3.6, Math.min(7, maxW / Math.max(1, cols)));
      const used = Math.min(rows, list.length);
      list.forEach((c, k) => { const col = Math.floor(k / rows), odd = col % 2 && used > 1 ? sp / 2 : 0;
        dots.push({ c, cls, x: xRight - col * sp * 0.88, y: yMid + ((k % rows) - (used - 1) / 2) * sp + odd, r: Math.min(2.7, sp * 0.4) }); });
    };
    for (let s = 0; s < K; s++) {
      const here = flow.filter((c) => !c.dropped && c.stage === s && !(c.waiting && s <= 1)).sort((a, b) => a.id - b.id);
      const room = s ? (X[s] - X[s - 1]) * 0.34 : X[0] - 16;
      cluster(here, X[s] - NW / 2 - 7, cy, room, hgt[s] + 8, "live");
    }
    cluster(gateCos.slice().sort((a, b) => a.id - b.id), gateX - 10, (gateSpan[0] + gateSpan[1]) / 2, (gateX - X[1]) * 0.7, Math.max(28, gateSpan[1] - gateSpan[0] + 10), "wait");
    for (let s = 0; s < K; s++) {
      if (!gone[s]) continue;
      const d = dropPath(s), list = flow.filter((c) => c.dropped && c.stage === s).sort((a, b) => a.id - b.id);
      list.forEach((c, k) => dots.push({ c, cls: "gone", x: d.x1 + 8 + (k % 10) * 5.4, y: d.y1 - Math.floor(k / 10) * 5.4, r: 1.9 }));
    }
    const R = Math.min(W * 0.36, H * 0.46);
    for (const d of dots) {
      const a = rnd(d.c.id, 5) * Math.PI * 2, r = Math.sqrt(rnd(d.c.id, 6)) * R;
      d.cx0 = W * 0.5 + Math.cos(a) * r * 1.5; d.cy0 = H * 0.46 + Math.sin(a) * r * 0.7;
      d.bend = (rnd(d.c.id, 7) - 0.5) * 70; d.adelay = (d.x / W) * 420 + rnd(d.c.id, 8) * 160;
    }
    // a company that moved on since the last refresh travels from its old stage to its place now
    const prev = state.flowPrev || new Map();
    for (const d of dots) { const was = prev.get(d.c.id); if (was != null && was < d.c.stage && !d.c.dropped) d.from = { x: X[was], y: cy, delay: rnd(d.c.id, 4) * 300 }; }
    // the gate and reply labels sit right above what they count
    const sendTag = $(".g-send", stage), replyTag = $(".g-reply", stage);
    if (sendTag) { sendTag.style.left = `${gateX}px`; sendTag.style.top = `${Math.max(0, gateSpan[0] - 34)}px`; }
    if (replyTag) { replyTag.style.left = `${X[3]}px`; replyTag.style.top = `${Math.max(0, top[3] - 34)}px`; }
  };
  state.flowPrev = new Map(flow.map((c) => [c.id, c.stage]));
  // ---- lights
  const lights = state.flowLights && state.flowLights.key === n.join(",") ? state.flowLights.list : [];
  state.flowLights = { key: n.join(","), list: lights };
  let spawnAt = 0;
  const fate = (i) => { // what a company at stage i does next, weighted by the real counts
    const next = i < K - 1 ? n[i + 1] : 0, drop = gone[i], gate = i === 1 ? waitN : 0;
    let r = Math.random() * Math.max(1, n[i]);
    if ((r -= next) < 0) return "next"; if ((r -= gate) < 0) return "gate"; if ((r -= drop) < 0) return "drop"; return "rest";
  };
  const spawn = () => { const l = { i: 0, p: 0, lane: 0.12 + Math.random() * 0.76, trail: [], mode: "", age: 0 }; l.mode = fate(0); if (l.mode === "rest") return; lights.push(l); };
  const stepLight = (l, dt) => {
    let pos;
    if (l.mode === "next" || l.mode === "gate") {
      const r = ribbon(l.i); l.p += dt / 2600;
      if (l.mode === "gate" && l.i === 1) { const tg = tAtX(r, gateX - 12); if (l.p >= tg) { l.mode = "wait"; l.age = 0; } }
      if (l.mode === "next" && l.p >= 1) { l.i += 1; l.p = 0; l.mode = l.i >= K - 1 ? "arrive" : fate(l.i); l.age = 0; if (l.mode === "drop") l.p = 0; }
      if (l.mode === "next" || l.mode === "gate") pos = at(r, ease.ioSine(Math.min(1, l.p)), l.lane);
    }
    if (l.mode === "drop") { const d = dropPath(l.i); l.p += dt / 1500; if (l.p >= 1) return null; pos = dropAt(d, ease.in2(l.p)); }
    if (l.mode === "rest" || l.mode === "arrive" || l.mode === "wait") { l.age += dt; if (l.age > 700) return null; pos = l.trail[l.trail.length - 1]; }
    if (!pos) return null;
    if (l.mode !== "rest" && l.mode !== "arrive" && l.mode !== "wait") { l.trail.push({ x: pos.x, y: pos.y }); if (l.trail.length > 14) l.trail.shift(); }
    return pos;
  };
  // ---- drawing
  const rr = (x, y, w, h, r) => { g.beginPath(); g.roundRect ? g.roundRect(x, y, w, h, r) : g.rect(x, y, w, h); };
  const draw = (now) => {
    raf = 0; if (!host.isConnected) { cleanup(); return; }
    const dt = last ? Math.min(50, now - last) : 16; last = now;
    if (!still()) { frames++; if (dt > 24) slow++; }
    const P = pal, reveal = intro ? ease.out3(Math.min(1, (now - t0) / 1300)) : 1;
    g.clearRect(0, 0, W, H);
    const since = now - t0, layerA = asm ? Math.max(0, Math.min(1, (since - 1250) / 550)) : 1, asmDone = !asm || since > 2000;
    g.save(); g.beginPath(); g.rect(0, 0, 20 + (W - 20) * reveal, H); g.clip(); g.globalAlpha = layerA;
    // moved-on ribbons
    for (let i = 0; i < K - 1; i++) {
      if (!n[i + 1]) continue;
      const r = ribbon(i), grad = g.createLinearGradient(r.x0, 0, r.x1, 0);
      grad.addColorStop(0, P.dark ? "rgba(92, 150, 250,.30)" : "rgba(10,111,181,.20)"); grad.addColorStop(1, P.dark ? "rgba(92, 150, 250,.17)" : "rgba(10,111,181,.11)");
      g.beginPath(); g.moveTo(r.x0, r.s); g.bezierCurveTo(r.xm, r.s, r.xm, r.t, r.x1, r.t); g.lineTo(r.x1, r.t + r.h); g.bezierCurveTo(r.xm, r.t + r.h, r.xm, r.s + r.h, r.x0, r.s + r.h); g.closePath();
      g.fillStyle = grad; g.fill();
      g.beginPath(); g.moveTo(r.x0, r.s); g.bezierCurveTo(r.xm, r.s, r.xm, r.t, r.x1, r.t);
      g.strokeStyle = P.dark ? "rgba(120,230,255,.45)" : "rgba(10,111,181,.35)"; g.lineWidth = 1; g.stroke();
    }
    // stopped: a grey ribbon falls from the bottom of the stage to a pool
    for (let i = 0; i < K; i++) {
      if (!gone[i]) continue;
      const d = dropPath(i), grad = g.createLinearGradient(0, d.y0, 0, d.y1);
      grad.addColorStop(0, P.dark ? "rgba(140,155,180,.38)" : "rgba(90,105,130,.30)"); grad.addColorStop(1, P.dark ? "rgba(140,155,180,.06)" : "rgba(90,105,130,.05)");
      g.beginPath(); g.moveTo(d.x0, d.y0); g.bezierCurveTo(d.x0 + (d.x1 - d.x0) * 0.75, d.y0, d.x1, d.y1 - 40, d.x1, d.y1);
      g.strokeStyle = grad; g.lineWidth = d.w; g.lineCap = "butt"; g.stroke();
      g.fillStyle = P.grey; g.globalAlpha = 0.9 * layerA; g.font = "500 11px system-ui, sans-serif"; g.textBaseline = "middle";
      g.fillText(`${gone[i]} stopped`, d.x1 + 8 + Math.min(10, gone[i]) * 5.4 + 4, d.y1); g.globalAlpha = layerA;
    }
    // stage columns
    for (let i = 0; i < K; i++) {
      if (!hgt[i]) continue;
      if (P.dark) { g.shadowColor = "rgba(92, 150, 250,.55)"; g.shadowBlur = 12; }
      g.fillStyle = P.acc; rr(X[i] - NW / 2, top[i], NW, hgt[i], 4); g.fill(); g.shadowBlur = 0;
      if (gone[i]) { const gh = Math.max(2, gone[i] * unit); g.fillStyle = P.grey; rr(X[i] - NW / 2, top[i] + hgt[i] - gh, NW, gh, 3); g.fill(); }
    }
    // your gate: a steady amber bar where drafts wait for your approval (no pulsing: it is a state, not an alert)
    if (waitN) {
      const y0 = gateSpan[0] - 7, y1 = gateSpan[1] + 7;
      if (P.dark) { g.shadowColor = "rgba(255,180,60,.6)"; g.shadowBlur = 10; }
      g.fillStyle = P.amber; rr(gateX - 2, y0, 4, Math.max(16, y1 - y0), 2); g.fill(); g.shadowBlur = 0;
    }
    g.globalAlpha = 1;
    // lights (only once the chart has formed; none with reduced motion)
    if (!still() && reveal >= 1 && asmDone) {
      if (now > spawnAt && lights.length < (frames > 90 && slow > 45 ? 14 : 34) && n[0] > 1) { spawn(); spawnAt = now + 360 + Math.random() * 260; }
      g.globalCompositeOperation = P.dark ? "lighter" : "source-over";
      for (let k = lights.length - 1; k >= 0; k--) {
        const l = lights[k], pos = stepLight(l, dt);
        if (!pos) { lights.splice(k, 1); continue; }
        const fading = l.mode === "rest" || l.mode === "arrive" || l.mode === "wait";
        const a = fading ? 1 - l.age / 700 : l.mode === "drop" ? 1 - l.p : Math.min(1, l.trail.length / 4);
        const col = l.mode === "drop" ? P.grey : l.mode === "gate" || l.mode === "wait" ? P.amber : P.acc;
        const tr = l.trail;
        for (let j = 1; j < tr.length; j++) {
          g.globalAlpha = a * (j / tr.length) * 0.5; g.strokeStyle = col; g.lineWidth = 1.6;
          g.beginPath(); g.moveTo(tr[j - 1].x, tr[j - 1].y); g.lineTo(tr[j].x, tr[j].y); g.stroke();
        }
        g.globalAlpha = a; g.fillStyle = col;
        if (P.dark) { g.shadowColor = col; g.shadowBlur = 8; }
        g.beginPath(); g.arc(pos.x, pos.y, fading ? 2.2 * (1 - l.age / 1400) : 2.2, 0, Math.PI * 2); g.fill(); g.shadowBlur = 0;
      }
      g.globalCompositeOperation = "source-over"; g.globalAlpha = 1;
    }
    g.restore();
    // companies
    const revealX = 20 + (W - 20) * reveal;
    for (const d of dots) {
      let x = d.x, y = d.y, fly = 0;
      if (asm && since < 2000) { // assembling: from the cloud to this company's place, along a gentle curve
        const p = Math.min(1, Math.max(0, (since - 300 - d.adelay) / 1000)), e = ease.io3(p), u = 1 - e;
        const mx = (d.cx0 + d.x) / 2 - (d.y - d.cy0) * d.bend / 300, my = (d.cy0 + d.y) / 2 + (d.x - d.cx0) * d.bend / 300;
        x = u * u * d.cx0 + 2 * u * e * mx + e * e * d.x; y = u * u * d.cy0 + 2 * u * e * my + e * e * d.y; fly = p > 0 && p < 1 ? 1 : 0;
      } else if (d.from && !still()) {
        const p = Math.min(1, Math.max(0, (now - t0 - 400 - d.from.delay) / 1200)), e = ease.io3(p);
        x = d.from.x + (d.x - d.from.x) * e; y = d.from.y + (d.y - d.from.y) * e - Math.sin(Math.PI * e) * 18;
        if (p >= 1) d.from = null;
      }
      d.sx = x; d.sy = y;
      const a = asm && since < 2000 ? Math.min(1, since / 300) : intro ? Math.max(0, Math.min(1, (revealX - x) / 50)) : 1;
      if (!a) continue;
      const on = hover === d;
      g.globalAlpha = a * (d.cls === "gone" ? 0.55 : 1);
      g.fillStyle = d.cls === "gone" ? P.grey : d.cls === "wait" || d.c.waiting ? P.amber : P.acc;
      if (fly && P.dark) { g.shadowColor = g.fillStyle; g.shadowBlur = 6; }
      g.beginPath(); g.arc(x, y, on ? d.r + 1.6 : d.r, 0, Math.PI * 2); g.fill(); g.shadowBlur = 0;
      if (on) { g.globalAlpha = 0.5; g.lineWidth = 1.5; g.strokeStyle = g.fillStyle; g.beginPath(); g.arc(x, y, d.r + 5, 0, Math.PI * 2); g.stroke(); }
    }
    g.globalAlpha = 1;
    const busy = reveal < 1 || (asm && since < 2200) || dots.some((d) => d.from) || (!still() && n[0] > 1);
    if (visible && !document.hidden && busy) raf = requestAnimationFrame(draw);
  };
  const kick = () => { if (!raf) raf = requestAnimationFrame(draw); };
  const size = () => { const r = cv.getBoundingClientRect(); W = Math.max(300, Math.round(r.width)); H = Math.max(170, Math.round(r.height));
    cv.width = W * dpr; cv.height = H * dpr; g.setTransform(dpr, 0, 0, dpr, 0, 0); place(); lights.length = 0; };
  const pick = (e) => {
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    let best = null, bd = 10 * 10;
    for (const d of dots) { const dd = ((d.sx ?? d.x) - x) ** 2 + ((d.sy ?? d.y) - y) ** 2; if (dd < bd) { bd = dd; best = d; } }
    return best;
  };
  cv.addEventListener("pointermove", (e) => {
    const d = pick(e); if (d === hover) return; hover = d; cv.style.cursor = d ? "pointer" : "";
    if (!d) { tip.hidden = true; kick(); return; }
    const c = d.c;
    tip.innerHTML = `<b>${esc(c.name)}</b>${c.is_demo ? ' <span class="tag demo">Demo</span>' : ""}<span>${c.dropped ? "Stopped · " : ""}${esc(c.waiting ? "Draft waiting for your approval" : c.status_label)}</span>`;
    tip.hidden = false; tip.style.left = `${Math.min(W - 10, Math.max(10, d.sx ?? d.x))}px`; tip.style.top = `${d.sy ?? d.y}px`; kick();
  });
  cv.addEventListener("pointerleave", () => { hover = null; tip.hidden = true; kick(); });
  cv.addEventListener("click", (e) => { const d = pick(e); if (d) location.hash = d.cls === "wait" ? "#/approvals" : `#/company/${d.c.id}`; });
  const io = new IntersectionObserver((ents) => { if (!host.isConnected) { cleanup(); return; } visible = ents.some((x) => x.isIntersecting); if (visible && !seen) { seen = true; t0 = performance.now();
      if (asm) { const cols = $(".flow-cols", host); cols?.classList.replace("waiting", "intro"); cols?.classList.add("slow"); setTimeout(() => stage.classList.remove("assembling"), 1800); } } if (visible) kick(); }, { threshold: 0.35 });
  io.observe(cv);
  const onVis = () => { if (!document.hidden) { last = 0; kick(); } };
  document.addEventListener("visibilitychange", onVis);
  let rz = 0; const onResize = () => { if (!host.isConnected) { cleanup(); return; } clearTimeout(rz); rz = setTimeout(() => { size(); kick(); }, 120); };
  addEventListener("resize", onResize);
  const mo = new MutationObserver(() => { if (!host.isConnected) cleanup(); else { readPal(); kick(); } });
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  function cleanup() { removeEventListener("resize", onResize); document.removeEventListener("visibilitychange", onVis); io.disconnect(); mo.disconnect(); }
  readPal(); size(); kick();
}

// Tone of the current stage, by who acts and whether it is stuck.
const STEP_TONE = { active: "accent", waiting: "accent", you: "blue", blocked: "amber", failed: "red", "stopped-red": "red", stopped: "grey", done: "green" };
// Company: the deal as a real staircase to the meeting. Solid steps are done, the lit one is where the deal stands (the
// company's own coin is on it), the glass ones are still ahead. The coin climbs only when the deal has moved since you
// last looked, so the movement always tells you something.
const ST = { w: 60, dx: 24, dy: 15, rise: 23, base: 34, floor: 232 };
const stepTop = (i) => ST.floor - ST.base - i * ST.rise;
const stepSpot = (i) => [i * ST.w + ST.w / 2 - ST.dx / 2, stepTop(i) - ST.dy / 2];
function dealStepper(c, working) {
  const p = pathState(c), tone = STEP_TONE[p.mode] || "accent", { w, dx, dy, floor } = ST;
  const kind = (i) => p.mode === "done" || i < p.i ? (p.mode === "done" && i === PATH_STAGES.length - 1 ? "done win" : "done") : i === p.i ? `here tone-${tone}${working && p.mode === "active" ? " working" : ""}` : "";
  const blocks = PATH_STAGES.map((st, i) => {
    const x = i * w, y = stepTop(i), from = i ? stepTop(i - 1) : floor, k = kind(i), done = k.startsWith("done");
    const mark = done ? `<path class="s-ck" d="M${x + w / 2 - 6} ${y + 18}l4.2 4.4 8-8.6"/>` : `<text x="${x + w / 2}" y="${y + 23}">${i + 1}</text>`;
    return `<g class="s ${k}" style="--k:${i}"><path class="s-r" d="M${x} ${y}V${from}l${-dx} ${-dy}V${y - dy}Z"/><path class="s-t" d="M${x} ${y}h${w}l${-dx} ${-dy}h${-w}Z"/>
      <path class="s-f" d="M${x} ${y}h${w}V${floor}h${-w}Z"/><path class="s-sh" d="M${x} ${y}h${w}V${floor}h${-w}Z"/><path class="s-e" d="M${x} ${y}h${w}"/>${mark}</g>`; }).join("");
  const at = p.mode === "done" ? PATH_STAGES.length - 1 : p.i, [tx, ty] = stepSpot(at);
  return `<div class="stair" data-stair="${at}" data-co="${c.id}"><svg viewBox="-30 -4 456 248" aria-hidden="true">
      <defs><linearGradient id="st-sh" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="a"/><stop offset="1" class="b"/></linearGradient></defs>
      <path class="s-floor" d="M-24 ${floor - 13}L0 ${floor + 5}H424V${floor - 4}Z"/>${blocks}
      <g class="s-coin" style="transform:translate(${tx}px,${ty}px);--c:${faceColor(c.name)}"><ellipse class="c-sh" rx="15" ry="4.6"/><circle class="c-b" cx="-3" cy="-17" r="16"/><circle class="c-f" cy="-17" r="16"/><circle class="c-r" cy="-17" r="13"/><text y="-12.6">${esc(initials(c.name))}</text></g></svg>
    <ol aria-label="Deal stage ${p.i + 1} of ${PATH_STAGES.length}: ${esc(PATH_STAGES[p.i])}">${PATH_STAGES.map((st, i) => `<li class="${kind(i)}"${i === at ? ' aria-current="step"' : ""}>${esc(st)}</li>`).join("")}</ol></div>`;
}
function climbStairs() {
  const el = $(".stair"); if (!el) return;
  const to = +el.dataset.stair, key = `climb:${el.dataset.co}`, from = Math.min(to, +(sessionStorage.getItem(key) ?? 0));
  sessionStorage.setItem(key, to);
  if (from === to || !animateOK()) return;
  const pos = ([x, y]) => `translate(${x}px, ${y}px)`, frames = [{ transform: pos(stepSpot(from)), easing: "cubic-bezier(.2,.7,.4,1)" }];
  for (let i = from; i < to; i++) {
    const [x1, y1] = stepSpot(i), [x2, y2] = stepSpot(i + 1);
    frames.push({ transform: pos([(x1 + x2) / 2, Math.min(y1, y2) - 13]), easing: "cubic-bezier(.6,0,.8,.4)" }, { transform: pos([x2, y2]), easing: "cubic-bezier(.2,.7,.4,1)" });
  }
  $(".s-coin", el).animate(frames, { duration: 260 * (to - from), delay: 350, fill: "backwards" });
}

// "What happens next" for a company: the current step (and who acts), the next two steps, and who the email
// goes to — so the path to the meeting is readable without opening anything else.
const STEP_PLAN = [
  ["Agent", "Reads the website and keeps every source"], ["Agent", "Scores it against your ICP rubric"],
  ["Agent", "Finds the right decision-maker"], ["Agent", "Writes a first email from real signals"],
  ["You", "Approve and send. If there's no reply in a few business days, a follow-up draft appears"],
  ["Agent", "Reads the reply and drafts your answer with rule-checked times"], ["You", "Confirm a 30-minute intro call"],
];
function whatNext(c, contact) {
  const p = pathState(c);
  const stopped = ["stopped", "stopped-red"].includes(p.mode), stuck = ["blocked", "failed"].includes(p.mode);
  let rows;
  if (p.mode === "done") rows = [`<li class="now"><b>Done</b><span>${esc(c.next_action || "Intro call booked")}</span></li>`, `<li><b>You</b><span>Run the call. The agent keeps the record and CRM in step.</span></li>`];
  else if (stopped) rows = [`<li class="now stop"><b>Stopped</b><span>${esc(p.note)}</span></li>`, `<li><b>You</b><span>${c.status === "disqualified" ? "Disagree? Use “Qualify anyway” in the menu to continue." : "No further outreach will be sent."}</span></li>`];
  else {
    const youNow = p.mode === "you" || stuck;
    rows = [`<li class="now ${stuck ? "stop" : ""}"><b>${youNow ? "You, now" : "Agent, now"}</b><span>${esc(p.note)}</span></li>`,
      ...STEP_PLAN.slice(p.i + 1, p.i + 3).map(([who, what], k) => `<li><b>${who === "You" ? "You" : "Agent"}${k ? ", later" : ", next"}</b><span>${esc(what)}</span></li>`)];
  }
  return `<div class="deal-next-steps"><div class="dn-h">What happens next</div><ol>${rows.join("")}</ol>
    ${contact && !stopped ? `<div class="dn-to">Emails go to <b>${esc(contact.name)}</b>, ${esc(contact.title || "")}</div>` : ""}</div>`;
}

// Compact deal path: one flat segment per stage, so progress reads the same everywhere.
// Filled = done, the bright one = where the deal is now. Point at a segment to read its stage.
function miniPath(c) {
  const p = pathState(c), tone = STEP_TONE[p.mode] || "accent";
  return `<span class="mini3d mode-${p.mode} tone-${tone}" role="img" aria-label="Stage ${p.i + 1} of ${PATH_STAGES.length}: ${esc(PATH_STAGES[p.i])}. ${esc(p.note)}">
    <span class="p7">${PATH_STAGES.map((s, i) => `<i class="${p.mode === "done" || i < p.i ? "done" : i === p.i ? "here" : ""}" data-s="${i + 1}. ${esc(s)}"></i>`).join("")}</span>
    <span class="m3-n">${p.i + 1}/${PATH_STAGES.length}</span></span>`;
}

// A 0–100 share as a flat, rounded meter (KPI progress). Point at it to read the percentage.
const clamp100 = (v) => Math.max(0, Math.min(100, v || 0));
// `key` (optional) names what the value measures, so it can animate from its old value when it changes (see settleMotion).
const keyAttr = (key) => key ? ` data-k="${esc(key)}"` : "";
const bar3d = (v, tone = "data", cls = "", key = "") => `<span class="meter tone-${tone} ${cls}"${keyAttr(key)} style="--v:${clamp100(v).toFixed(1)}" aria-hidden="true">
  <span class="mt-fill"></span><span class="mt-pct">${Math.round(clamp100(v))}%</span></span>`;
// ICP score: a track with the qualify line marked on it, so a glance says "in" or "out" and by how much.
// Point at it (or tab to it) and it opens up to say the gap in words.
const scoreCell = (s, key = "") => {
  if (s == null) return '<span class="faint">—</span>';
  const th = +state.meta?.icp_threshold || 65, v = Math.round(s), gap = v - th;
  const tone = gap >= 0 ? "in" : gap >= -15 ? "near" : "out";
  const say = gap >= 0 ? `${gap ? `${gap} above` : "Right on"} the ${th} needed` : `${-gap} short of ${th}`;
  return `<span class="sc tone-${tone}" tabindex="0"${keyAttr(key)} style="--v:${clamp100(s)};--th:${th}" role="img" aria-label="ICP score ${v} of 100, ${say}">
    <span class="sc-track"><span class="sc-fill"></span><span class="sc-th"></span></span><b>${v}</b><span class="sc-tip">${say}</span></span>`;
};
// Placeholder where an agent is still producing a value (Attio's enrichment pattern). Shown only while agents are
// actually running, so the motion always means "an agent is working on this right now".
const agentsRunning = () => (state.meta?.active_tasks || 0) > 0;
const isWorking = (c) => WORKING.has(c.status) && agentsRunning();
const pending = (label) => `<span class="fill-pending" role="img" aria-label="${esc(label)}" title="${esc(label)}"></span>`;
const demoTag = (c) => c?.is_demo ? '<span class="tag demo" title="Fictional demo company">Demo</span>' : "";
const emailStatus = (s) => {
  if (!s) return "";
  const demo = s.startsWith("demo-"); const base = s.replace("demo-", "");
  const tone = { verified: "green", accept_all: "amber", unknown: "", unverified: "", invalid: "red" }[base] ?? "";
  const label = { verified: "Verified", accept_all: "Accept-all", unknown: "Unverified", unverified: "Unverified", invalid: "Invalid" }[base] || base;
  return `<span class="pill ${tone}" title="${demo ? "Demo directory value, not a real check" : "Email verification status"}">${label}${demo ? " · demo" : ""}</span>`;
};
const VERDICT = { met: ["green", "Met"], partial: ["amber", "Partly met"], not_met: ["red", "Not met"], unknown: ["", "Unknown"] };
const verdictPill = (s) => `<span class="pill ${VERDICT[s]?.[0] || ""}">${VERDICT[s]?.[1] || s}</span>`;
const CLASS_TONE = { interested: "green", meeting_requested: "green", meeting_proposed: "green", reschedule_requested: "blue", objection: "amber", product_question: "blue", out_of_office: "", unclear: "amber", not_interested: "", unsubscribe: "red" };
const CLASS_LABEL = { interested: "Interested", not_interested: "Not interested", meeting_requested: "Meeting requested", meeting_proposed: "Time proposed", reschedule_requested: "Reschedule", objection: "Objection", product_question: "Product question", out_of_office: "Out of office", unclear: "Unclear", unsubscribe: "Unsubscribe" };
const classPill = (c) => c ? `<span class="pill ${CLASS_TONE[c] || ""}">${CLASS_LABEL[c] || c}</span>` : '<span class="pill blue live">Classifying</span>';
const MEETING_LABEL = { confirmed: "Confirmed", tentative: "Tentative", cancelled: "Cancelled" };
const KIND_LABEL = { initial: "First email", reply: "Reply", follow_up: "Follow-up" };
const engineTag = (e) => !e ? "" : e === "rules" ? '<span class="tag" title="Fixed rules decided this. Groq is not connected">Rules</span>' :
  e === "human" ? '<span class="tag">Human</span>' : `<span class="tag" title="Generated by ${esc(e)}">Groq</span>`;
const agentLabel = (a) => state.meta?.agent_labels?.[a] || a;

function empty({ ic = "info", title, text = "", actions = "" }) {
  return `<div class="empty">${pic(ic, "", { size: "big" })}<h3>${esc(title)}</h3>${text ? `<p>${text}</p>` : ""}${actions ? `<div class="actions">${actions}</div>` : ""}</div>`;
}
const skeleton = (n = 4) => `<div class="card"><div class="card-body">${Array.from({ length: n }, (_, i) => `<div class="skeleton sk-line" style="width:${90 - i * 12}%"></div>`).join("")}</div></div>`;

// The record keeps every detail; the list says what happened in a few words. Anything without a short form here is
// shown as it was recorded, and the full record is always one click away.
const EVENT_ICON = { decision: "check", tool: "tool", transition: "arrow", error: "alert", retry: "refresh", warning: "alert", approval: "user", gate: "shield", learning: "memory", run: "play" };
const FIT_SAY = { qualified: "a good fit", disqualified: "not a fit", needs_review: "to be reviewed", "needs review": "to be reviewed" };
const PLAIN = [
  [/^Failed after \d+ attempt\(s\): (.+)$/, (m) => { const c = CAUSES.find(([re]) => re.test(m[1])); return [c ? c[2](1).replace(/^1 (\w)/, (_, x) => `The ${x}`) : "A step failed", c ? c[3] : m[1], "bad", "alert"]; }],
  [/^(.+?) in draft #\d+; it still needs approval$/, (m) => [m[1] === "Applied your writing rule" ? "Your writing rule was applied to the email" : m[1] === "New times from your calendar" ? "New call times were put in the email" : m[1], "The email still needs your approval", "you", "edit"]],
  [/^Growth Lead overrode ICP decision → (\w+)(?:: (.+))?$/, (m) => [`You marked it as ${FIT_SAY[m[1]] || m[1]}`, m[2] || "", m[1] === "qualified" ? "good" : "off", "user"]],
  [/^(Booked|Held) (.+? IST)(.*)$/, (m) => [m[1] === "Held" ? "Call time held" : "Call booked", m[2] + (/simulated|demo/.test(m[3]) ? " (demo calendar)" : ""), "good", "calendar"]],
  [/^Rescheduled from (.+? IST) to (.+? IST)(.*)$/, (m) => ["Call moved", `Now ${m[2]}, was ${m[1]}${/simulated/.test(m[3]) ? " (demo calendar)" : ""}`, "info", "calendar"]],
  [/^Meeting on (.+? IST) cancelled/, (m) => ["Call cancelled", m[1], "off", "calendar"]],
  [/^Meeting confirmed for (.+? IST)(.*)$/, (m) => ["Call confirmed", m[1], "good", "calendar"]],
  [/^Run #\d+ finished(?: with (\d+) failed task\(s\))?$/, (m) => ["The agents finished a round of work", m[1] ? `${plural(+m[1], "step")} didn't finish` : "Everything went through", m[1] ? "warn" : "good", "play"]],
  [/^Draft v(\d+) ready for approval: “(.+)” \(/, (m) => [+m[1] > 1 ? "New version of the email is ready" : "Email written", `“${m[2]}”`, "you", "mail"]],
  [/^Chose (.+?) \((.+?)\) — .*?(Email verified)?\.?$/, (m) => [`Picked ${m[1]} to write to`, m[2] + (m[3] ? ", email verified" : ""), "good", "user"]],
  [/^(.+?) returned no usable work emails/, () => ["No work email found", "You can add a contact yourself", "warn", "user"]],
  [/^Growth Lead approved draft #\d+(.*)$/, (m) => ["You approved the email", /with edits/.test(m[1]) ? "With your edits" : "", "good", "check"]],
  [/^Growth Lead rejected draft #\d+(?:: (.+))?$/, (m) => ["You rejected the email", m[1] || "", "off", "x"]],
  [/^Growth Lead edited draft #\d+/, () => ["You edited the email", "", "info", "edit"]],
  [/^Growth Lead asked to regenerate/, () => ["You asked for a new version", "", "info", "refresh"]],
  [/^(?:Blocked sending|Stopped \w+) draft #\d+: (.+)$/, (m) => ["An email was stopped before sending", m[1], "warn", "shield"]],
  [/^ICP ([\w ]+?) — score ([\d.]+)\/100/, (m) => [`Checked: ${FIT_SAY[m[1]] || m[1]}`, `Scored ${Math.round(m[2])} of 100`, m[1] === "qualified" ? "good" : m[1] === "disqualified" ? "off" : "you", "radar"]],
  [/^Added (\S+) from (\S+)/, (m) => ["Company added", m[1], "info", "plus"]],
  [/^Reply classified as (.+?) \(/, (m) => ["Reply read", m[1], "info", "inbox"]],
  [/^Drafted .*reply #\d+/, () => ["Answer written", "It needs your approval", "you", "mail"]],
  [/^Fetch website pages → (\d+) page/, (m) => [`Read ${plural(+m[1], "page")} of the website`, "", "info", "globe"]],
  [/^Fetch website pages failed: (.+)$/, (m) => ["Could not read the website", (CAUSES.find(([re]) => re.test(m[1])) || [])[3] || m[1], "bad", "globe"]],
  [/^Attempt (\d+) failed/, (m) => ["A try failed, so the agent tries again", `Try ${m[1]} did not work`, "warn", "refresh"]],
  [/^Signal extraction → (\d+) verbatim facts/, (m) => [`Found ${plural(+m[1], "useful fact")}`, "Each one is quoted from their website", "info", "search"]],
  [/^Profile: .+? — (.+?)(?:; |$)/, (m) => ["Company profile written", m[1].replace(", funding not found", ""), "good", "company"]],
  [/^Hunter search: (.+?) → (\d+) people/, (m) => [`Looked for ${/^[aeiou]/i.test(m[1]) ? "an" : "a"} ${m[1]}`, `${+m[2] ? plural(+m[2], "person", "people") : "Nobody"} found on Hunter`, "info", "search", "hunter"]],
  [/^Search contacts → (\d+) people from (.+)$/, (m) => [`Found ${plural(+m[1], "person", "people")}`, `In the ${m[2].replace(/^Demo/, "demo")}`, "info", "person"]],
  [/^CRM record updated in the local database only/, () => ["Company record updated", "Saved in Sprinto. No outside CRM is connected", "info", "store"]],
  [/^Pipeline resumed at (.+)$/, (m) => ["The agents picked it up again", `Starting from: ${m[1]}`, "info", "play"]],
  [/^Import from finder: (\d+) new, (\d+) duplicate/, (m) => ["Company search finished", `${m[1]} new, ${m[2]} already on your list`, "good", "company"]],
  [/^Shortlist: (.+)$/, (m) => ["Shortlist made", m[1].charAt(0).toUpperCase() + m[1].slice(1), "info", "radar"]],
  [/^Growth Lead set preference — (.+)$/s, (m) => ["You taught a rule", m[1].replace(/\{first\}/g, "their first name").replace(/\{sender\}/g, "your name"), "good", "memory"]],
  [/^Preference updated — (.+?) → (\w+)$/, (m) => [{ active: "You switched a rule on", disabled: "You switched a rule off" }[m[2]] || "A rule went back to how it was", m[1], m[2] === "active" ? "good" : "off", "memory"]],
  [/^Preference removed — (.+)$/s, (m) => ["You removed a rule", m[1], "off", "memory"]],
];
const KIND_TONE = { error: "bad", retry: "warn", warning: "warn", learning: "learn", decision: "good" };
function plainEvent(e) {
  for (const [re, f] of PLAIN) { const m = e.summary.match(re); if (m) { const [title, note, tone, ic, brand] = f(m); return { title, note, tone, ic, brand }; } }
  if (e.kind === "transition") { const m = e.summary.match(/^(.+?) → (.+?)(?:: (.+))?$/s); if (m) return { title: `Moved to ${m[2]}`, note: (m[3] || "").replace("Growth Lead", "you").replace(/^./, (x) => x.toUpperCase()), tone: /^Failed/.test(m[2]) ? "bad" : "info", ic: "move" }; }
  const cutAt = e.summary.search(/(: | — |\. )/), long = e.summary.length > 72 && cutAt > 12;
  return { title: long ? e.summary.slice(0, cutAt) : e.summary, note: long ? e.summary.slice(cutAt).replace(/^(: | — |\. )/, "") : "", tone: KIND_TONE[e.kind] || "info", ic: EVENT_ICON[e.kind] || "info" };
}
function eventRow(e, { showCompany = true } = {}) {
  const p = plainEvent(e), short = p.title === e.summary, tag = short ? "div" : "summary";
  const row = `<${tag} class="ev-g"${short ? "" : ' title="Show the exact record"'}>${pic(p.ic, p.tone, { brand: p.brand })}
    <span class="ev-b"><b>${esc(p.title)}</b>${p.note ? `<small>${esc(p.note)}</small>` : ""}</span>
    ${showCompany && e.company ? `<a class="ev-c" href="#/company/${e.company_id}">${face({ name: e.company })}<span>${esc(e.company)}</span></a>` : ""}<time title="${esc(fmtDateTime(e.ts))}">${relTime(e.ts)}</time>${short ? "<i></i>" : icon("chevron", "sm")}</${tag}>`;
  return short ? `<article class="event tn-${p.tone}">${row}</article>` : `<details class="event tn-${p.tone}">${row}<p class="ev-r"><b>${esc(agentLabel(e.agent))}</b>${esc(e.summary)}</p></details>`;
}
// the same list split by day, for a quick look back
function eventDays(list) {
  const day = (iso) => new Date(iso).toLocaleDateString("en-CA"), now = Date.now(), name = (k) => k === day(now) ? "Today" : k === day(now - 864e5) ? "Yesterday" : new Date(`${k}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  return [...new Set(list.map((e) => day(e.ts)))].map((k) => `<h4 class="ev-day">${name(k)}</h4>${list.filter((e) => day(e.ts) === k).map((e) => eventRow(e)).join("")}`).join("");
}

// ------------------------------------------------------------------ app state & routing
const state = { meta: null, page: null, live: null, busy: false, dirty: false, settle: 0 };
// True while agents are working, and for a few polls after they stop or after the user queued work,
// so pages always pick up the final state even when a run finishes between two polls.
const agentsBusy = () => (state.meta?.active_tasks || 0) > 0 || state.settle > 0;

// Sidebar icons: an outline with a soft fill of the same colour, so each page is easy to tell apart at a glance.
const navIcon = (k) => `<svg class="svg ph nv" viewBox="0 0 256 256" aria-hidden="true">${DUO[k]}</svg>`;

// The daily workflow, in pipeline order, then the agent's own pages.
const NAV = [["overview", "Overview", "home"], ["discovery", "Discovery", "radar"], ["pipeline", "Pipeline", "list"],
  ["approvals", "Approvals", "mailcheck"], ["inbox", "Inbox", "inbox"], ["meetings", "Meetings", "calendar"]];
const TOOLS = [["activity", "Agent activity", "activity"], ["learning", "Learning", "memory"], ["integrations", "Integrations", "plug"], ["settings", "Settings", "settings"]];

// The single most useful thing to do next, in priority order. Shown in the top bar and as the Overview's main action.
function nextStep(m = state.meta || {}) {
  if (!m.companies) return { label: "Import companies", href: "#/discovery", page: "discovery", why: "Start by giving the agent a list of company websites." };
  if (m.pending_replies) return { label: `Answer ${plural(m.pending_replies, "reply")}`, href: "#/approvals?kind=reply", page: "approvals", why: `${plural(m.pending_replies, "prospect")} replied and ${m.pending_replies === 1 ? "is" : "are"} waiting for your answer.` };
  if (m.awaiting_approval) return { label: `Review ${plural(m.awaiting_approval, "draft")}`, href: "#/approvals", page: "approvals", why: `${plural(m.awaiting_approval, "email")} ${m.awaiting_approval === 1 ? "is" : "are"} ready for your approval.` };
  if (m.needs_attention) return { label: `Read ${plural(m.needs_attention, "reply")}`, href: "#/inbox?f=needs_action", page: "inbox", why: "A prospect's reply needs your judgement." };
  if (m.needs_fixing) return { label: `Unblock ${plural(m.needs_fixing, "company")}`, href: "#/pipeline?status=needs_review,contact_missing,failed,rejected,cancelled", page: "pipeline", why: `${plural(m.needs_fixing, "company")} need${m.needs_fixing === 1 ? "s" : ""} a decision or a retry.` };
  if (m.active_tasks) return { label: "Watch the agents work", href: "#/activity", page: "activity", why: `${plural(m.active_tasks, "task")} running now.` };
  return { label: "Import more companies", href: "#/discovery", page: "discovery", why: "Nothing is waiting on you. Add companies to keep the pipeline full.", calm: true };
}

// ---- Sidebar. Two labelled groups (the daily workflow in pipeline order, then the agent's own pages), one highlight
// that glides to the page you open, live counts for work waiting on you, and an honest status card at the bottom.
// Laptops: a fixed panel that can shrink to an icon rail ([ key). Phones and tablets: the same panel as a drawer.
const NAV_GROUPS = [["Workflow", NAV], ["Agent", TOOLS]];
// panel or rail beside the page (wider than a phone); a drawer on phones
const desktopNav = () => !matchMedia("(max-width: 560px)").matches;
const tabletNav = () => matchMedia("(min-width: 561px) and (max-width: 960px)").matches;
const railOn = () => document.documentElement.classList.contains("is-rail");
function syncRail() {
  const root = document.documentElement;
  if (!tabletNav()) state.railOver = false;  // in a narrow window the full menu opens over the page, then folds away again
  root.classList.toggle("is-rail", desktopNav() && (tabletNav() ? !state.railOver : root.dataset.rail === "1"));
  root.classList.toggle("is-over", !!state.railOver); if (desktopNav() && $("#sb-scrim")) $("#sb-scrim").hidden = !state.railOver;
  const b = $("#sb-rail"), rail = root.classList.contains("is-rail"), say = rail ? "Expand menu" : "Collapse menu";
  if (b) { b.dataset.tip = `${say} ( [ )`; b.title = rail ? "" : `${say} ( [ )`; b.setAttribute("aria-label", say); b.setAttribute("aria-expanded", !rail); }
}

function renderNav(active) {
  const m = state.meta || {};
  const counts = { approvals: m.awaiting_approval, inbox: m.needs_attention };
  const prev = state.navCounts || {}; state.navCounts = counts;
  const link = ([key, label]) => {
    const n = counts[key] || 0, on = active === key;
    const moved = prev[key] != null && n !== (prev[key] || 0) ? (n > (prev[key] || 0) ? "up" : "down") : "";
    const tip = n ? `${label}: ${n.toLocaleString()} ${key === "inbox" ? (n === 1 ? "reply" : "replies") : (n === 1 ? "item" : "items")} waiting on you` : label;
    return `<a href="#/${key}" class="sb-link${on ? " active" : ""}" data-key="${key}" data-tip="${esc(tip)}"${on ? ' aria-current="page"' : ""}>
      <span class="sb-ic">${navIcon(key)}</span><span class="sb-fade sb-lbl">${label}</span>${n ? `<span class="sb-count ${moved}" aria-hidden="true">${n > 999 ? "999+" : n}</span><span class="sr">, ${n.toLocaleString()} waiting</span>` : ""}</a>`;
  };
  const navHtml = NAV_GROUPS.map(([g, items]) => `<div class="sb-group" role="group" aria-label="${g}"><div class="sb-gh" aria-hidden="true"><span class="sb-fade">${g}</span></div>${items.map(link).join("")}</div>`).join("");

  const ns = nextStep(m);
  const nextHtml = m.companies != null && ns.page !== active && active !== "overview" && !ns.calm
    ? `<a class="next-step sb-nextlink" href="${ns.href}" data-tip="Next: ${esc(ns.label)}" title="${esc(ns.why)}"><span class="sb-next-ic">${icon("arrow")}</span><span class="sb-fade"><span class="ns-k">Next</span>${esc(ns.label)}</span></a>` : "";
  if ($("#nextstep").dataset.html !== nextHtml) { $("#nextstep").innerHTML = nextHtml; $("#nextstep").dataset.html = nextHtml; }

  const dark = document.documentElement.dataset.theme === "dark";
  const live = (m.active_tasks || 0) > 0;
  const engine = m.llm?.available ? "Groq" : "Rules engine";
  const statusTip = live ? `Agents working: ${plural(m.active_tasks, "task")} running. Open agent activity` : `Agents idle · ${engine}${m.demo_companies ? " · demo data loaded" : ""}`;
  const footHtml = `<a class="sb-status${live ? " live" : ""}" href="#/activity" data-tip="${esc(statusTip)}" aria-label="${esc(statusTip)}">
      <span class="sb-ic">${navIcon("bot")}<i class="sb-sdot" aria-hidden="true"></i></span>
      <span class="sb-fade sb-st"><b>${live ? `Working on ${plural(m.active_tasks, "task")}` : "Agents idle"}</b><small>${live ? "Live · see activity" : `${engine}${m.demo_companies ? " · Demo data" : ""}`}</small></span>
      ${live ? '<span class="sb-fade sb-bar" aria-hidden="true"><i></i></span>' : ""}</a>
    <div class="sb-tools">
      <button class="sb-tool" id="theme-toggle" type="button" data-tip="${dark ? "Light theme" : "Dark theme"}" aria-label="${dark ? "Switch to light theme" : "Switch to dark theme"}" aria-pressed="${dark}">${icon(dark ? "sun" : "moon")}<span class="sb-fade">${dark ? "Light theme" : "Dark theme"}</span></button>
    </div>`;

  const nav = $("#nav");
  if (nav.dataset.html !== navHtml) { nav.innerHTML = navHtml; nav.dataset.html = navHtml; }
  if ($("#sidebar-foot").dataset.html !== footHtml) { $("#sidebar-foot").innerHTML = footHtml; $("#sidebar-foot").dataset.html = footHtml; }
  const waiting = (counts.approvals || 0) + (counts.inbox || 0), dot = $("#mbar-dot");
  if (dot) { dot.hidden = !waiting; $("#sb-open").setAttribute("aria-label", waiting ? `Open menu, ${plural(waiting, "item")} waiting on you` : "Open menu"); }
  placeInd();
}

// One highlight glides to the active page: it stretches toward where you clicked and settles there. It moves with a
// transform animation, which the browser runs off the main thread, and starts on the click itself, so it stays smooth
// while the next page is still being built. A new click retargets it from wherever it is (no stutter). Keyboard
// navigation, the first paint and reduced motion move it instantly.
function placeInd(force = false, target = null) {
  const ind = $("#sb-ind"), a = target || $("#nav a.active");
  if (!ind) return;
  if (!a || !a.offsetParent) { ind.classList.remove("on"); state.indY = null; return; }
  const box = ind.parentElement.getBoundingClientRect(), r = a.getBoundingClientRect();
  const y = Math.round(r.top - box.top), h = Math.round(r.height);
  if (!force && state.indY === y && state.indH === h) return;
  const instant = force || state.indY == null || state.lastInput === "key" || reducedMotion() || !ind.classList.contains("on");
  // where it is right now (mid-flight included), so an interrupted glide continues from there
  const cur = new DOMMatrixReadOnly(getComputedStyle(ind).transform === "none" ? undefined : getComputedStyle(ind).transform);
  const fromY = cur.m42, fromH = state.indH || h;
  state.indAnim?.cancel();
  ind.style.height = `${h}px`; ind.style.transform = `translateY(${y}px)`; ind.classList.add("on");
  state.indY = y; state.indH = h;
  if (instant || Math.abs(fromY - y) < 1) return;
  const dist = Math.abs(y - fromY), stretch = 1 + Math.min(0.55, dist / (h * 5));
  state.indAnim = ind.animate([
    { transform: `translateY(${fromY}px) scaleY(${fromH / h})` },
    { transform: `translateY(${fromY + (y - fromY) * 0.62}px) scaleY(${stretch})`, offset: 0.45 },
    { transform: `translateY(${y}px) scaleY(1)` },
  ], { duration: Math.round(Math.min(340, 200 + dist * 0.35)), easing: "cubic-bezier(0.23, 1, 0.32, 1)" });
}
// start the glide on the click itself, before the next page loads
document.addEventListener("click", (e) => {
  const a = e.target.closest?.("#nav a.sb-link");
  if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0 || a.classList.contains("active")) return;
  placeInd(false, a);
});

// Was the last action a key press or a pointer? Motion answers pointers; keyboard users get instant results.
addEventListener("pointerdown", () => { state.lastInput = "pointer"; }, true);
addEventListener("keydown", (e) => { if (!["Shift", "Control", "Alt", "Meta"].includes(e.key)) state.lastInput = "key"; }, true);
addEventListener("resize", () => placeInd(true));

// ---- icon rail: one click or "[" shrinks the panel to icons; the choice is remembered
function setRail(on) {
  const root = document.documentElement;
  if (state.lastInput === "key" || reducedMotion()) { root.classList.add("sb-instant"); setTimeout(() => root.classList.remove("sb-instant"), 50); }
  if (tabletNav()) { state.railOver = !on; syncRail(); }
  else {
    if (on) root.dataset.rail = "1"; else delete root.dataset.rail;
    syncRail();
    try { localStorage.setItem("sprinto-rail", on ? "1" : "0"); } catch { /* private mode */ }
  }
  hideTip(true);
  $("#sidebar-foot").dataset.html = ""; renderNav(parseRoute().name === "company" ? "pipeline" : parseRoute().name);
  placeInd(true);
}
document.addEventListener("click", (e) => { if (e.target.closest("#sb-rail") && desktopNav()) setRail(!railOn()); else if (state.railOver && (e.target.id === "sb-scrim" || e.target.closest("#sidebar a[href]"))) setRail(true); });
document.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable;
  if (e.key === "[" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey && !$(".overlay") && desktopNav()) { e.preventDefault(); setRail(!railOn()); }
  if (e.key === "Escape" && state.railOver && !$(".overlay")) { setRail(true); $("#sb-rail").focus({ preventScroll: true }); }
});

// ---- rail tooltips: the name of each icon. The first one waits a moment (no flicker while the pointer passes by),
// then moving along the rail shows each next name at once.
let tipTimer = null, tipShownAt = 0;
function showTip(el) {
  const tip = $("#sb-tip"), text = el.dataset.tip;
  if (!tip || !text) return;
  const go = () => {
    tip.textContent = text; tip.hidden = false;
    const r = el.getBoundingClientRect();
    tip.style.top = `${Math.round(r.top + r.height / 2)}px`; tip.style.left = `${Math.round(r.right + 10)}px`;
    tip.classList.add("on"); tipShownAt = Date.now();
  };
  clearTimeout(tipTimer);
  if (Date.now() - tipShownAt < 400 || !tip.hidden) go(); else tipTimer = setTimeout(go, 350);
}
function hideTip(now = false) {
  clearTimeout(tipTimer); const tip = $("#sb-tip"); if (!tip || tip.hidden) return;
  if (!now) tipShownAt = Date.now();
  tip.classList.remove("on"); tip.hidden = true;
}
for (const [ev, on] of [["mouseover", true], ["focusin", true], ["mouseout", false], ["focusout", false]]) {
  document.addEventListener(ev, (e) => {
    const el = e.target.closest?.("#sidebar [data-tip]");
    if (!el || !railOn()) return;
    if (on) showTip(el); else if (!el.contains(e.relatedTarget)) hideTip();
  });
}
document.addEventListener("click", (e) => { if (e.target.closest?.("#sidebar")) hideTip(true); });

// ---- phones and tablets: the sidebar slides over the page. Esc, the dim backdrop, a link or a swipe left closes it;
// focus stays inside while it is open and returns to the menu button afterwards.
const sb = () => $("#sidebar");
function syncDrawerMode() {
  syncRail();
  const open = sb().classList.contains("open");
  if (desktopNav()) { sb().inert = false; if (open) closeDrawer(false); }
  else sb().inert = !open;
  placeInd(true);
}
function openDrawer() {
  const side = sb(), scrim = $("#sb-scrim");
  side.inert = false; side.classList.add("open"); scrim.hidden = false;
  requestAnimationFrame(() => scrim.classList.add("on"));
  document.body.classList.add("sb-lock"); $("#sb-open").setAttribute("aria-expanded", "true");
  placeInd(true);
  setTimeout(() => ($("#nav a.active", side) || $("a,button", side))?.focus({ preventScroll: true }), 30);
}
function closeDrawer(returnFocus = true) {
  const side = sb(), scrim = $("#sb-scrim");
  if (!side.classList.contains("open")) return;
  side.classList.remove("open"); side.style.transform = ""; side.style.transition = "";
  scrim.classList.remove("on"); scrim.style.opacity = "";
  setTimeout(() => { if (!side.classList.contains("open")) { scrim.hidden = true; if (!desktopNav()) side.inert = true; } }, reducedMotion() ? 0 : 320);
  document.body.classList.remove("sb-lock"); $("#sb-open").setAttribute("aria-expanded", "false");
  if (returnFocus) $("#sb-open").focus({ preventScroll: true });
}
document.addEventListener("click", (e) => {
  if (e.target.closest("#sb-open")) return openDrawer();
  if (e.target.closest("#sb-close") || e.target.id === "sb-scrim") return closeDrawer();
  if (!desktopNav() && e.target.closest("#sidebar a[href]")) closeDrawer(false);
});
document.addEventListener("keydown", (e) => {
  const side = sb();
  if (!side?.classList.contains("open")) return;
  if (e.key === "Escape") { e.preventDefault(); closeDrawer(); return; }
  if (e.key !== "Tab") return;
  const items = $$("a[href],button:not([disabled])", side).filter((x) => x.offsetParent);
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1];
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
});
matchMedia("(max-width: 560px)").addEventListener("change", syncDrawerMode);
matchMedia("(max-width: 960px)").addEventListener("change", () => { syncRail(); $("#sidebar-foot").dataset.html = ""; renderNav(parseRoute().name === "company" ? "pipeline" : parseRoute().name); placeInd(true); });

// swipe left to close: the drawer follows the finger, resists being pulled the wrong way, and a quick flick
// (over 0.11 px/ms) closes it even when it moved only a little
(() => {
  let x0 = 0, y0 = 0, t0 = 0, dx = 0, dragging = false, tracking = false, swallowClick = false;
  document.addEventListener("pointerdown", (e) => {
    const side = sb();
    if (desktopNav() || !side.classList.contains("open") || !side.contains(e.target) || e.button !== 0) return;
    tracking = true; dragging = false; x0 = e.clientX; y0 = e.clientY; t0 = performance.now(); dx = 0;
  });
  document.addEventListener("pointermove", (e) => {
    if (!tracking) return;
    const side = sb(), mx = e.clientX - x0, my = e.clientY - y0;
    if (!dragging) {
      if (Math.abs(my) > 10 && Math.abs(my) > Math.abs(mx)) { tracking = false; return; } // a scroll, not a swipe
      if (Math.abs(mx) < 8) return;
      dragging = true; side.setPointerCapture?.(e.pointerId); side.style.transition = "none";
    }
    dx = mx < 0 ? mx : mx * 0.15;
    side.style.transform = `translateX(${dx}px)`;
    $("#sb-scrim").style.opacity = String(Math.max(0, 1 + Math.min(0, dx) / side.offsetWidth));
  });
  const end = () => {
    if (!tracking) return; tracking = false;
    if (!dragging) return;
    const side = sb(), v = Math.abs(dx) / Math.max(1, performance.now() - t0);
    swallowClick = true; setTimeout(() => { swallowClick = false; }, 0);
    side.style.transition = ""; $("#sb-scrim").style.opacity = "";
    if (dx < -side.offsetWidth * 0.35 || (dx < -12 && v > 0.11)) closeDrawer(false); else side.style.transform = "";
  };
  document.addEventListener("pointerup", end); document.addEventListener("pointercancel", end);
  document.addEventListener("click", (e) => { if (swallowClick && sb().contains(e.target)) { e.preventDefault(); e.stopPropagation(); } }, true);
})();

document.addEventListener("click", (e) => {
  if (!e.target.closest("#theme-toggle")) return;
  const root = document.documentElement, next = root.dataset.theme === "dark" ? "light" : "dark";
  const apply = () => {
    root.dataset.theme = next;
    try { localStorage.setItem("sprinto-theme", next); } catch { /* private mode */ }
    $("#sidebar-foot").dataset.html = ""; renderNav(parseRoute().name === "company" ? "pipeline" : parseRoute().name);
  };
  // the new theme spreads out in a circle from the switch you pressed; without View Transitions, colours cross-fade
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return apply();
  if (document.startViewTransition) {
    const b = e.target.closest("#theme-toggle").getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2;
    const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    document.startViewTransition(apply).ready.then(() => root.animate(
      { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
      { duration: 620, easing: "cubic-bezier(.2,.7,.2,1)", pseudoElement: "::view-transition-new(root)" })).catch(() => {});
  } else {
    root.classList.add("theme-fade"); apply(); setTimeout(() => root.classList.remove("theme-fade"), 400);
  }
});

function parseRoute(hash = location.hash) {
  const [path, qs] = hash.replace(/^#\/?/, "").split("?");
  const [name, id] = path.split("/");
  return { name: name || "overview", id: id ? +id : null, query: Object.fromEntries(new URLSearchParams(qs || "")) };
}

async function refreshMeta() {
  try { state.meta = await api("GET", "/api/meta"); } catch { /* keep last */ }
  if (state.meta?.serverless && (state.meta.active_tasks || state.meta.finder_running)) pump();
  // The app was updated on the server: reload so this tab never keeps running an old version.
  const loaded = document.documentElement.dataset.assetVersion, latest = state.meta?.asset_version;
  if (loaded && latest && loaded !== latest) {
    if (!state.dirty) { location.reload(); return; }
    if (!state.updateNoticed) { state.updateNoticed = true; toast("A new version of the app is ready. Save or discard your edits to load it."); }
  }
  renderNav(parseRoute().name === "company" ? "pipeline" : parseRoute().name);
}

async function route() {
  if (state.asking) return;
  if (state.dirty) {
    const to = location.hash; state.asking = true;
    const leave = await ask("Leave without saving?", state.dirtySay || "You changed this email and have not saved it. Leaving discards your edits.", "Discard changes");
    state.asking = false;
    if (!leave) { history.replaceState(null, "", state.at || "#/overview"); return; }
    if (location.hash !== to) history.replaceState(null, "", to);
  }
  state.at = location.hash;
  state.dirty = false; state.dirtySay = ""; state.live = null;
  document.body.classList.remove("quiet");
  const r = parseRoute();
  // remember the list you came from (with its filters) so "back" on a company page returns you to it
  if (["overview", "pipeline", "approvals", "inbox", "meetings", "discovery"].includes(r.name)) state.cameFrom = location.hash || "#/overview";
  const page = PAGES[r.name] || PAGES.overview;
  renderNav(r.name === "company" ? "pipeline" : r.name);
  const main = $("#main");
  // Moving within the same page (another draft, another filter) swaps the content in place: no loading skeleton
  // and no page fade, so working through a queue never flashes. A new page gets both.
  const samePage = state.lastPage === r.name && main.firstElementChild;
  state.lastPage = r.name;
  if (samePage) document.body.classList.add("quiet");
  else main.innerHTML = `<div class="page">${skeleton(5)}</div>`;
  try {
    await page(main, r);
    // gauge numbers count up as their arcs sweep in (first render only, never on background refreshes)
  }
  catch (e) {
    main.innerHTML = `<div class="page">${empty({ ic: "alert", title: e.status === 404 ? "Not found" : "Something went wrong", text: esc(e.message), actions: '<a class="btn" href="#/overview">Back to overview</a>' })}</div>`;
  }
  main.focus({ preventScroll: true });
}

// Approvals keyboard flow: J / K move through the queue, Ctrl+Enter approves & sends from anywhere on the page.
document.addEventListener("keydown", (e) => {
  if (!location.hash.startsWith("#/approvals") || $(".overlay") || $(".menu")) return;
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "");
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !typing) { e.preventDefault(); ($("#approve-send") || $("#send"))?.click(); return; }
  if (typing || e.ctrlKey || e.metaKey || e.altKey || !["j", "k"].includes(e.key)) return;
  const items = $$("#queue [data-q]"), at = items.findIndex((a) => a.classList.contains("selected"));
  const next = items[at + (e.key === "j" ? 1 : -1)];
  if (next) { e.preventDefault(); next.click(); }
});

// ---- Quick jump (Ctrl+K, "/" or the search button): any page, company or task in two keystrokes.
let finderCache = null;
async function openFinder() {
  if ($(".finder")) return;
  $$(".menu").forEach((m) => m.remove());
  const ov = document.createElement("div");
  ov.className = "overlay finder-ov";
  ov.innerHTML = `<div class="finder" role="dialog" aria-modal="true" aria-label="Go to a page, company or task">
    <div class="finder-in">${icon("search")}<input id="fq" placeholder="Go to a page, company or task" autocomplete="off" spellcheck="false" aria-label="Search"><kbd>Esc</kbd></div>
    <div class="finder-list" role="listbox" id="fl"><div class="finder-empty">Loading</div></div>
    <div class="finder-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>Enter</kbd> open</span><span><kbd>Ctrl</kbd><kbd>K</kbd> from anywhere</span></div></div>`;
  document.body.appendChild(ov);
  const input = $("#fq", ov);
  input.focus();
  let sel = 0, shown = [];
  const close = () => { ov.remove(); document.removeEventListener("keydown", onKey, true); };
  ov.addEventListener("mousedown", (e) => { if (e.target === ov) close(); });
  const m = state.meta || {}, ns = nextStep(m);
  const base = [
    { group: "Next step", label: ns.label, sub: ns.why, href: ns.href, ic: { approvals: "mail", inbox: "inbox", discovery: "plus", pipeline: "arrow", activity: "play" }[ns.page] || "mail" },
    ...NAV.map((n) => ({ group: "Pages", label: n[1], href: `#/${n[0]}`, nav: n[0] })),
    ...TOOLS.map((n) => ({ group: "Pages", label: n[1], href: `#/${n[0]}`, nav: n[0] })),
    ...(m.pending_replies ? [{ group: "Tasks", label: "Answer replies", sub: plural(m.pending_replies, "reply") + " waiting", href: "#/approvals?kind=reply", ic: "inbox" }] : []),
    ...(m.awaiting_approval ? [{ group: "Tasks", label: "Review drafts", sub: plural(m.awaiting_approval, "draft") + " waiting", href: "#/approvals", ic: "mailcheck" }] : []),
    { group: "Tasks", label: "Live results", sub: "Companies, emails, replies and calls, updating by themselves", href: "#/overview", ic: "activity" },
    { group: "Tasks", label: "Import companies", sub: "Paste websites, upload a CSV or load demo data", href: "#/discovery", ic: "plus" },
    { group: "Tasks", label: "Book a meeting", href: "#/meetings", ic: "calendar" },
    { group: "Tasks", label: "Switch light or dark theme", run: () => $("#theme-toggle")?.click(), ic: "moon" },
    { group: "Tasks", label: "How Sprinto works", sub: "Your pipeline, stage by stage, in a short animation", run: () => openStory(), ic: "play" },
  ];
  const render = () => {
    const q = input.value.trim().toLowerCase();
    const companies = (finderCache?.rows || []).map((c) => ({ group: "Companies", label: c.name, sub: c.domain || "", href: `#/company/${c.id}`, face: c.name, key: c.status_label, end: `${c.icp_score != null ? `<span class="fi-fit">Fit <b>${Math.round(c.icp_score)}</b></span>` : ""}${statusPill(c.status, c.status_label)}` }));
    const all = [...base, ...companies];
    shown = (q ? all.filter((x) => `${x.label} ${x.sub || ""} ${x.key || ""}`.toLowerCase().includes(q)) : [...base.filter((x) => x.group !== "Tasks"), ...companies.slice(0, 4), ...base.filter((x) => x.group === "Tasks")]).slice(0, q ? 14 : 30);
    sel = Math.max(0, Math.min(sel, shown.length - 1));
    let g = "";
    $("#fl", ov).innerHTML = shown.map((x, i) => { const h = x.group !== g ? `<div class="finder-group">${x.group}</div>` : ""; g = x.group;
      return `${h}<div class="finder-item${x.nav ? " fi-page" : x.face ? " fi-co" : ""} ${i === sel ? "on" : ""}" role="option" aria-selected="${i === sel}" data-i="${i}">${x.face ? face({ name: x.face }, "avatar") : x.nav ? `<span class="sb-ic" data-key="${x.nav}">${navIcon(x.nav)}</span>` : ART[x.ic] ? pic(x.ic) : `<span class="pic">${icon(x.ic || "arrow")}</span>`}
        <div class="grow"><div class="t">${esc(x.label)}</div>${x.sub ? `<div class="s">${esc(x.sub)}</div>` : ""}</div>${x.end ? `<span class="fi-end">${x.end}</span>` : ""}</div>`; }).join("")
      || `<div class="finder-empty">Nothing matches “${esc(input.value)}”. Try a company name, a domain or a page.</div>`;
    $$(".finder-item", ov).forEach((el) => { el.onmousemove = () => { if (sel !== +el.dataset.i) { sel = +el.dataset.i; mark(); } }; el.onclick = () => go(shown[+el.dataset.i]); });
  };
  const mark = () => $$(".finder-item", ov).forEach((el) => { const on = +el.dataset.i === sel; el.classList.toggle("on", on); el.setAttribute("aria-selected", on); });
  const go = (x) => { if (!x) return; close(); if (x.run) x.run(); else location.hash = x.href; };
  const onKey = (e) => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(0, Math.min(shown.length - 1, sel + (e.key === "ArrowDown" ? 1 : -1))); mark(); $(".finder-item.on", ov)?.scrollIntoView({ block: "nearest" }); }
    else if (e.key === "Enter") { e.preventDefault(); go(shown[sel]); }
  };
  document.addEventListener("keydown", onKey, true);
  input.oninput = () => { sel = 0; render(); };
  render();
  if (!finderCache || Date.now() - finderCache.t > 15000) {
    try { finderCache = { t: Date.now(), rows: await api("GET", "/api/companies?sort=recent") }; } catch { finderCache = { t: 0, rows: [] }; }
    if (ov.isConnected) render();
  }
}
document.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openFinder(); }
  else if (e.key === "/" && !typing && !$(".overlay")) { e.preventDefault(); openFinder(); }
});
document.addEventListener("click", (e) => { if (e.target.closest("[data-finder]")) { hideTip(true); closeDrawer(false); openFinder(); } });

// Motion that means something changed. A score or meter (anything with data-k) moves from its old value to its new
// one, 300 ms easing out, only when the value differs from the last time it was on screen: a plain visit or the
// background refresh shows it still. The agent-working shimmers all run on the page clock, so re-rendered rows
// keep sweeping in step instead of restarting.
const lastValue = new Map();
function settleMotion(root) {
  const within = (sel) => [...(root.matches(sel) ? [root] : []), ...root.querySelectorAll(sel)];
  const still = reducedMotion();
  for (const el of within("[data-k]")) {
    const v = parseFloat(el.style.getPropertyValue("--v")), prev = lastValue.get(el.dataset.k);
    lastValue.set(el.dataset.k, v);
    if (still || prev === undefined || Number.isNaN(v) || Math.abs(prev - v) < 0.5) continue;
    el.querySelector(".sc-fill, .mt-fill, .w-fill")?.animate([{ width: `${prev}%` }, { width: `${v}%` }],
      { duration: 300, easing: "cubic-bezier(.33, 1, .68, 1)" });
  }
  for (const el of within(".fill-pending")) el.getAnimations().forEach((a) => { a.startTime = 0; });
  // two-line previews fade out at the bottom only when there is more text than fits (never on text shown in full)
  requestAnimationFrame(() => { for (const el of within(".witem .sub")) el.classList.toggle("clipped", el.scrollHeight > el.clientHeight + 2); });
  // counts that went up since they were last on screen roll up to the new value
  for (const el of within("[data-cnt]")) {
    const v = +el.textContent, prev = lastValue.get(el.dataset.cnt);
    lastValue.set(el.dataset.cnt, v);
    if (!still && prev !== undefined && v > prev) tween(450, (k) => { el.textContent = Math.round(prev + (v - prev) * k); });
  }
}
new MutationObserver((records) => records.forEach((r) => r.addedNodes.forEach((n) => { if (n.nodeType === 1) settleMotion(n); })))
  .observe(document.body, { childList: true, subtree: true });

// While the app is open, new replies come in by themselves. The server sets how often, for everybody together.
async function lookForMail() {
  if (!state.meta?.reads_mail || state.meta.paused || Date.now() - (state.mailAt || 0) < (state.meta.mail_every || 60) * 1000) return;
  state.mailAt = Date.now();
  try {
    const r = await api("POST", "/api/mailbox/check");
    if (r.new) { toast(`${plural(r.new, "new reply", "new replies")}. The agent is reading ${r.new === 1 ? "it" : "them"} now`); await refreshMeta(); }
  } catch { /* the Integrations page shows what is wrong */ }
}

setInterval(async () => {
  if (document.visibilityState !== "visible") return;
  const before = state.meta?.active_tasks || 0;
  await refreshMeta();
  lookForMail();
  if (before > 0 && !(state.meta?.active_tasks)) state.settle = Math.max(state.settle, 1);
  if (state.live && !state.busy && !state.dirty && !$(".overlay") && !$(".menu")) {
    document.body.classList.add("quiet"); // background refresh: content updates without replaying entrance motion
    try { await state.live(); } catch { /* transient */ }
  }
  if (state.settle > 0) state.settle--;
}, 2000);

const page = (head, body, cls = "") => `<div class="page ${cls}">${agentBanner()}${head}${body}</div>`;
// Page header: big title (with a round back button on detail pages), one line of context, actions on the right.
const head = (title, sub = "", actions = "", crumb = "") => {
  const back = crumb && (crumb.match(/href="([^"]+)"/) || [])[1];
  return `<div class="page-head"><div class="head-row">${back ? (() => { const to = (back.match(/#\/(\w+)/) || [])[1] || "list"; return `<a class="back-btn" href="${back}" aria-label="Back to ${to}" title="Back to ${to}">${icon("back")}</a>`; })() : ""}
    <div><h1>${title}</h1>${sub ? `<p class="sub">${sub}</p>` : ""}</div></div>${actions ? `<div class="actions">${actions}</div>` : ""}</div>`;
};
// Initials bubble with a stable colour per company (stands in for the people avatars in the reference).
const FACE_COLORS = ["#1a7890", "#b0540f", "#7352d0", "#217a54", "#bd3753", "#3567c9", "#87660b", "#3b7180"]; // white initials read at 4.5:1 or better on each
const initials = (name) => {
  const words = (name || "?").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[^A-Za-z0-9 ]/g, " ").split(/\s+/).filter(Boolean);
  return (words.length > 1 ? words[0][0] + words[1][0] : (words[0] || "?").slice(0, 2)).toUpperCase();
};
const faceColor = (name) => FACE_COLORS[[...(name || "")].reduce((a, ch) => a + ch.charCodeAt(0), 0) % FACE_COLORS.length];
const face = (c, cls = "face") => `<span class="${cls}" style="--c:${faceColor(c.name)}" title="${esc(c.name)}">${esc(initials(c.name))}</span>`;
const faces = (list, max = 6) => list.length ? `<div class="faces">${list.slice(0, max).map((c) => face(c)).join("")}${list.length > max ? `<span class="face more">+${list.length - max}</span>` : ""}</div>` : '<div class="faces"><span class="none">None yet</span></div>';
// Companies behind a number, as a stack of 3D coins: point at the stack and it fans out, point at a coin to see
// the company's name, click to open it. "+N" goes to the full list behind the number.
const coins = (list, moreHref, empty = "None yet", max = 4) => list.length
  ? `<div class="coins" style="--n:${Math.min(list.length, max)}">${list.slice(0, max).map((c, i) => `<a class="coin" href="#/company/${c.id}" style="--i:${i};--c:${faceColor(c.name)}" aria-label="Open ${esc(c.name)}"><span>${esc(initials(c.name))}</span><em>${esc(c.name)}</em></a>`).join("")}${list.length > max ? `<a class="coin more" href="${moreHref}" style="--i:${max}" aria-label="See all ${list.length}"><span>+${list.length - max}</span><em>See all ${list.length}</em></a>` : ""}</div>`
  : `<div class="coins"><span class="none">${esc(empty)}</span></div>`;

// One key number, as a raised panel: a glass tube filled to its real share, the number, what it means, one way in.
const kpiTile = ({ tone, ic, key, label, n, unit, pct: share, note, href, go, list }) => `<div class="kp-t t-${tone}">
    <div class="kp-tube"><div class="tube" style="--p:${(clamp100(share) / 100).toFixed(3)}" role="img" aria-label="${Math.round(clamp100(share))}%"><i class="tb-f"${n ? "" : " hidden"}></i><i class="tb-g"></i></div><b aria-hidden="true">${Math.round(clamp100(share))}%</b></div>
    <div class="kp-x"><div class="kp-l">${pic(ic)}${label}</div><div class="kp-n"><b data-cnt="${key}">${n}</b> ${unit}</div><p>${note}</p></div>
    <div class="kp-b">${n ? `${coins(list, href, "", 3)}<a class="btn sm" href="${href}">${go}</a>` : ""}</div></div>`;

// ------------------------------------------------------------------ Overview
async function pageOverview(main) {
  const d = await api("GET", "/api/overview");
  const m = d.metrics; state.overviewMetrics = m;
  if (!m.discovered) {
    const who = ["Agent", "Agent", "Agent", "Agent", "You approve", "Agent sorts it", "You confirm"];
    const what = ["Reads the public website and keeps every source", "Scores it against your ICP rubric", "Finds the right decision-maker",
      "Writes a first email from real signals", "Nothing is sent without you", "Classifies the reply and drafts a response", "A rule-checked 30-minute slot"];
    main.innerHTML = page(head("From a list of websites to booked intro calls", "Give the agent company websites. It does the research and writing; you make every decision that reaches a prospect."),
      `<section class="card story" id="story" aria-label="How Sprinto works"></section>
      <div class="card welcome"><ol class="welcome-path">${PATH_STAGES.map((st, i) => `<li style="--i:${i}" class="${who[i].startsWith("You") ? "you" : ""}">
          <span class="node"></span><div class="title">${st}</div><div class="who">${who[i]}</div><div class="sub">${what[i]}</div></li>`).join("")}</ol>
        <div class="welcome-foot"><div><b>Start with your own list</b>, or try the whole flow on ten fictional companies first. Demo data is labelled everywhere and never emails anyone.</div>
          <div class="actions"><button class="btn" id="load-demo">${icon("play")}Try with demo companies</button><a class="btn primary" href="#/discovery">${icon("plus")}Import websites</a></div></div></div>`);
    mountStory($("#story"), { found: 120, fit: 42, email: 38, reply: 6, meet: 2 }, { example: true });
    $("#load-demo").onclick = (e) => withBusy(e.currentTarget, async () => {
      const r = await api("POST", "/api/discovery/demo");
      toast(`${r.created.length} demo companies added. Research has started`); location.hash = "#/discovery";
    });
    return;
  }
  const hours = Math.floor(m.minutes_saved / 60), mins = m.minutes_saved % 60;
  const g = d.groups || { waiting: [], qualified: [], meetings: [] };
  const pctOf = (a, b) => (b ? Math.max(a ? 4 : 0, Math.min(100, (100 * a) / b)) : 0);
  // One list of everything that needs the Growth Lead, replies first; each row opens its detail on the right.
  const items = [
    ...d.pending_drafts.map((x) => ({ key: `d${x.id}`, pile: x.kind === "reply" ? "reply" : "email", line: `${x.contact?.name ? `To ${x.contact.name}: ` : ""}${x.subject}`, name: x.company.name, demo: x.company.is_demo, sub: x.subject, tag: KIND_LABEL[x.kind], tone: x.kind === "reply" ? "blue" : "accent",
      company: x.company, draft: x, contact: x.contact, href: `#/approvals?draft=${x.id}`, cta: x.kind === "reply" ? "Review reply" : "Review email" })),
    ...d.attention.map((c) => ({ key: `c${c.id}`, pile: { needs_review: "fit", contact_missing: "contact" }[c.status] || "stuck", line: c.status === "needs_review" ? `Scored ${Math.round(c.icp_score || 0)} of 100, needs ${+state.meta?.icp_threshold || 65}` : c.status === "contact_missing" ? "Fits your rules, but no work email was found" : c.last_error || c.next_action || c.status_label, name: c.name, demo: c.is_demo, sub: c.status === "failed" && c.last_error ? c.last_error : c.next_action || c.status_label, tag: c.status_label, tone: STATUS_TONE[c.status] || "",
      company: c, contact: c.contact, href: `#/company/${c.id}`, cta: c.status === "failed" ? "Open and retry" : "Open company" })),
    ...(d.suggested_rules ? [{ key: "rules", pile: "rule", line: "Nothing changes in new emails until you accept them", name: `${plural(d.suggested_rules, "writing rule")} learned from your edits`, sub: "Nothing changes in new drafts until you accept them", tag: "Your OK", tone: "blue", rule: true, href: "#/learning", cta: "Review rules" }] : []),
  ];
  const tab = state.ovTab || "needs";
  // everything waiting on you, as one pile per kind of decision; the pile is as high as the work in it
  const idle = (...s) => (d.flow || []).filter((c) => !c.waiting && s.includes(c.status)).length;
  const piles = [["reply", m.pending_replies, "reply to answer", "replies to answer", "#/approvals?kind=reply"], ["email", m.awaiting_approval - m.pending_replies, "email to approve", "emails to approve", "#/approvals"],
    ["fit", idle("needs_review"), "company to check", "companies to check", "#/pipeline?status=needs_review"], ["contact", idle("contact_missing"), "contact to add", "contacts to add", "#/pipeline?status=contact_missing"],
    ["stuck", idle("failed", "rejected", "cancelled", "follow_up_due", "replied"), "to pick up again", "to pick up again", "#/pipeline?status=failed,rejected,cancelled,follow_up_due,replied"], ["rule", d.suggested_rules || 0, "writing rule to check", "writing rules to check", "#/learning"]]
    .map(([key, n, one, many, href]) => ({ key, n, say: n === 1 ? one : many, href, list: items.filter((x) => x.pile === key) })).filter((p) => p.n && p.list.length);
  const pile = piles.find((p) => p.key === state.ovPile) || piles[0], shownItems = pile ? pile.list.slice(0, 5) : [], todo = piles.reduce((t, p) => t + p.n, 0);
  const sel = shownItems.find((x) => x.key === state.ovSel) || shownItems[0];
  const after = piles[(piles.indexOf(pile) + 1) % piles.length] === pile ? null : piles[(piles.indexOf(pile) + 1) % piles.length];
  const PILE_IC = { reply: "reply", email: "mail", fit: "target", contact: "person", stuck: "refresh", rule: "bulb" };
  const discs = (n) => `<svg class="pile" viewBox="0 0 96 84" aria-hidden="true"><defs><linearGradient id="pl-g"><stop offset="0" stop-color="#061a3c" stop-opacity=".4"/><stop offset=".24" stop-color="#fff" stop-opacity=".34"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#061a3c" stop-opacity=".45"/></linearGradient></defs><ellipse class="pl-s" cx="48" cy="73" rx="42" ry="9"/>${Array.from({ length: Math.min(n, 6) }, (_, k) => { const y = 62 - k * 9; return `<g style="--k:${k}"><path d="M8 ${y}v6.5a40 10 0 0 0 80 0v-6.5z"/><path class="pl-l" d="M8 ${y}v6.5a40 10 0 0 0 80 0v-6.5z"/><ellipse cx="48" cy="${y}" rx="40" ry="10"/><ellipse class="pl-i" cx="48" cy="${y}" rx="29" ry="6.6"/></g>`; }).join("")}</svg>`;
  const detail = (it) => {
    if (!it) return "";
    if (it.rule) return `<div class="detail"><div class="detail-head"><div><div class="k">Learned from your edits</div><div class="big">${esc(it.name)}</div></div></div>
      <p class="muted" style="margin:6px 0 14px">You made the same kind of change to several drafts, so the agent wrote it down as a rule. It is only applied to new emails once you accept it, and you can switch it off at any time.</p>
      <div class="actionbar"><div class="meta"><span>Kind<b>Writing rule</b></span></div><a class="btn primary pill-cta" href="#/learning">Review rules</a></div></div>`;
    const c = it.company, ct = it.contact;
    return `<div class="detail">
      <div class="detail-head">
        <div><div class="k">${it.draft ? "Waiting for your approval" : "Needs your decision"}</div><div class="big">${esc(it.name)} ${demoTag(c)}</div></div>
        <div><div class="k">Stage</div>${statusPill(c.status, it.draft ? state.meta?.status_labels?.[c.status] : it.tag)}<div style="margin-top:8px">${miniPath(c)}</div></div>
        <div><div class="k">Decision-maker</div>${ct ? `<div class="row" style="gap:10px">${face({ name: ct.name || ct.first_name || "?" }, "avatar")}<div style="min-width:0"><div class="truncate"><b>${esc(ct.name || "")}</b></div><div class="small faint truncate">${esc(ct.title || "")}</div></div></div>` : '<span class="faint">Not found yet</span>'}</div>
      </div>
      <div class="tiles">
        <a class="tile" href="#/company/${c.id}"><span class="go">${icon("arrow", "sm")}</span><div class="v">${c.icp_score != null ? Math.round(c.icp_score) : "—"}</div><div class="k">ICP score</div></a>
        <div class="tile"><div class="k">${it.draft ? "Subject" : "Next step"}</div><div class="txt">${esc(it.draft ? it.draft.subject : it.sub || "—")}</div></div>
        <div class="tile"><div class="k">${it.draft ? "Built from" : "Last activity"}</div><div class="txt">${it.draft ? esc((it.draft.evidence || []).map((e) => e.claim).slice(0, 2).join("; ") || "Reply template") : relTime(c.last_activity_at)}</div></div>
      </div>
      <div class="actionbar"><div class="meta"><span>Kind<b>${esc(it.tag)}</b></span></div>
        <div class="row"><a class="btn icon" href="#/company/${c.id}" title="Open company" aria-label="Open company">${icon("file")}</a><a class="btn primary pill-cta" href="${it.href}">${it.cta}</a></div></div></div>`;
  };
  const ns = nextStep({ ...(state.meta || {}), ...m, companies: m.discovered, pending_replies: m.pending_replies });
  // one line of system health: what is live, what is simulated, and anything failing
  const hs = (d.health || []).filter((h) => ["db", "llm", "hunter", "email", "calendar", "crm"].includes(h.key));
  const shortName = { db: "Database", llm: "Groq", hunter: "Hunter", email: "Email", calendar: "Calendar", crm: "CRM" };
  const hgroups = [["ok", "Live", ["connected"]], ["sim", "Practice only", ["simulated"]], ["sim", "Saved in Sprinto", ["local_only"]], ["off", "Not connected", ["not_configured", "disabled"]]].map(([t, l, st]) => [t, l, hs.filter((h) => st.includes(h.status)).map((h) => shortName[h.key])]).filter((x) => x[2].length);
  const health = hs.length ? `<div class="health"><a href="#/integrations" aria-label="What is connected. Open Integrations">${hgroups.map(([tone, label, names]) => `<span class="hs ${tone}"><i></i>${label}<em>${names.join(", ")}</em></span>`).join("")}</a>
      <a href="#/activity"><span class="hs ${m.failed_tasks ? "bad" : "ok"}"><i></i>${m.failed_tasks ? `${plural(m.failed_tasks, "step")} didn't finish` : "Every step finished"}</span>${m.active_tasks ? `<span class="hs run"><i></i>${plural(m.active_tasks, "step")} running</span>` : ""}</a></div>` : "";
  main.innerHTML = page(head("Overview", esc(ns.why),
      `<a class="btn icon" href="#/discovery" title="Import companies" aria-label="Import companies">${icon("plus")}</a><a class="btn primary" href="${ns.href}">${esc(ns.label)}</a>`),
    `<div id="live-slot"></div>${health}${journey(m)}
    <section class="card work ov-work" aria-label="Your work">
      <div class="work-tabs" role="tablist">
        <button role="tab" data-ovtab="needs" class="${tab === "needs" ? "active" : ""}">Needs you <span class="n">${todo}</span></button>
        <button role="tab" data-ovtab="activity" class="${tab === "activity" ? "active" : ""}">Recent activity</button>
      </div>
      <div class="work-head"><h3>${tab === "needs" ? (piles.length ? `${plural(todo, "decision")} waiting for you` : "Nothing needs you right now") : "What just happened"}</h3>${tab === "activity" ? '<a class="link small" href="#/activity">All activity</a>' : ""}</div>
      ${tab === "needs" ? (piles.length ? `<div class="piles" role="group" aria-label="Kinds of decision">${piles.map((p) => `<button type="button" class="pl pl-${p.key}${p === pile ? " on" : ""}" data-pile="${p.key}" aria-pressed="${p === pile}">${discs(p.n)}<span><b>${art(PILE_IC[p.key] || "doc")}${p.n}</b>${p.say}</span></button>`).join("")}</div>
          <div class="work-body dec"><div class="dis">${shownItems.map((it) => `<button type="button" class="di${it === sel ? " selected" : ""}" data-sel="${it.key}" aria-expanded="${it === sel}">
            ${it.rule ? `<span class="avatar rule-av" aria-hidden="true">${icon("memory", "sm")}</span>` : face({ name: it.name }, "avatar")}<span class="di-t"><b>${esc(it.name)}</b><small>${esc(it.line || "")}</small></span>${icon("chevron", "sm")}</button>`).join("")}
            ${pile.n > shownItems.length ? `<a class="btn sm di-all" href="${pile.href}">See all ${pile.n}</a>` : ""}
            ${shownItems.length < 3 && after ? `<button type="button" class="di-next" data-pile="${after.key}">${art(PILE_IC[after.key] || "doc")}<span><small>After this</small><b>${after.n} ${after.say}</b></span>${icon("arrow", "sm")}</button>` : ""}</div>
          <div id="ov-detail">${detail(sel)}</div></div>`
        : `<div class="work-body single">${empty({ ic: "check", title: "You're all caught up", text: "Nothing is waiting on you. New drafts and replies appear here." })}</div>`)
      : `<div class="work-body single"><div class="timeline">${eventDays(d.activity.slice(0, 8)) || empty({ title: "No activity yet" })}</div></div>`}
    </section>
    <section class="card flow-card" aria-label="Company flow"><div class="flow-head"><div><div class="k">Companies in play</div><div class="v">${m.discovered}</div></div>
        <div class="flow-act"><span class="status-chip"><span class="sdot ${m.active_tasks ? "live" : ""}"></span>${m.active_tasks ? `${m.active_tasks} running` : "Agents idle"}</span><a class="btn k3" href="#/pipeline">Open pipeline${icon("arrow")}</a></div></div>
      <div id="flow"></div></section>
    <section class="card kpi-card" aria-label="Key numbers"><div class="kp">
        ${kpiTile({ tone: "blue", ic: "target", key: "kpi-qualified", label: "Qualified", n: m.qualified, unit: "companies", pct: pctOf(m.qualified, m.researched), note: m.researched ? `of ${m.researched} researched fit your ICP` : "Import companies to start", href: "#/pipeline?sort=score", go: "See companies", list: g.qualified })}
        ${kpiTile({ tone: "amber", ic: "mail", key: "kpi-waiting", label: "Waiting on you", n: m.awaiting_approval, unit: m.awaiting_approval === 1 ? "draft" : "drafts", pct: pctOf(m.awaiting_approval, m.qualified), note: m.awaiting_approval ? "written and ready for your review" : "New drafts land here", href: "#/approvals", go: "Review drafts", list: g.waiting })}
        ${kpiTile({ tone: "green", ic: "calendar", key: "kpi-meetings", label: "Meetings booked", n: m.meetings, unit: m.meetings === 1 ? "call" : "calls", pct: pctOf(m.meetings, m.qualified), note: m.meetings ? `from ${m.qualified} qualified companies` : "Appear once prospects reply", href: "#/meetings", go: "See calls", list: g.meetings })}
      </div><div class="kpi-foot">
        <span title="Estimated from completed agent tasks">Time saved <b>${hours ? `${hours}h ` : ""}${mins}m</b> <span class="faint">est.</span></span><span>Agent success <b>${pct(m.success_rate)}</b></span>
        ${m.failed_tasks ? `<a class="link" href="#/activity?show=failed">Failed tasks <b style="color:var(--red)">${m.failed_tasks}</b></a>` : ""}</div></section>`);
  mountLive($("#live-slot"));
  mountFlow($("#flow"), d.flow || [], m);
  $$("[data-ovtab]").forEach((b) => b.onclick = () => { state.ovTab = b.dataset.ovtab; pageOverview(main); });
  $$("[data-pile]").forEach((b) => b.onclick = () => { state.ovPile = b.dataset.pile; state.ovSel = null; pageOverview(main).then(() => $(`.pl[data-pile="${state.ovPile}"]`)?.focus({ preventScroll: true })); });
  // wide: the choice opens beside the list. Narrow: it opens right under the row you pressed.
  const dh = $("#ov-detail"), wb = $(".work-body.dec");
  if (dh && wb) {
    let narrow = null;
    const seat = () => { const s = $(".di.selected"); if (narrow) s.after(dh); else wb.append(dh); dh.hidden = narrow && s.getAttribute("aria-expanded") !== "true"; };
    new ResizeObserver(() => { const nw = wb.clientWidth < 780, on = $(".di.selected", wb); if (nw === narrow || !on || !wb.isConnected) return; narrow = nw; wb.classList.toggle("narrow", nw); on.setAttribute("aria-expanded", !nw || !!state.ovSel); seat(); }).observe(wb);
    $$("[data-sel]").forEach((el) => el.onclick = () => {
      const shut = narrow && el.classList.contains("selected") && el.getAttribute("aria-expanded") === "true"; state.ovSel = shut ? null : el.dataset.sel;
      $$(".di").forEach((x) => { x.classList.toggle("selected", x === el); x.setAttribute("aria-expanded", x === el && !shut); });
      dh.innerHTML = detail(items.find((x) => x.key === el.dataset.sel)); seat();
    });
  }
  state.live = async () => { if (agentsBusy() && !lv.edit) await pageOverview(main); };
}

// The path from a list of websites to a booked meeting, with the one next step highlighted.
// Hidden once the first meeting is confirmed.
function journey(m) {
  if (m.meetings > 0) return "";
  const steps = [
    { done: m.discovered > 0, title: "Import companies", text: `${m.discovered} added`, href: "#/discovery", cta: "Import" },
    { done: m.researched > 0 && !m.active_tasks, title: "Agent researches & drafts", text: m.active_tasks ? `${plural(m.active_tasks, "task")} running` : `${m.qualified} qualified of ${m.researched}`, href: "#/pipeline", cta: "Pipeline" },
    { done: m.sent > 0, title: "Review & send", text: m.awaiting_approval ? `${m.awaiting_approval} waiting for you` : m.sent ? `${m.sent} sent` : "Nothing to review yet", href: "#/approvals", cta: "Review drafts" },
    { done: m.replies > 0 && !m.pending_replies, title: "Handle replies", text: m.pending_replies ? `${m.pending_replies} response${m.pending_replies === 1 ? "" : "s"} to approve` : m.replies ? `${m.replies} received` : state.meta?.demo_companies ? "Use “Simulate reply” in the inbox" : "Waiting for prospects", href: m.pending_replies ? "#/approvals" : "#/inbox", cta: m.pending_replies ? "Review response" : "Open inbox" },
    { done: false, title: "Book the meeting", text: "Confirm a rule-compliant slot", href: "#/meetings", cta: "Meetings" },
  ];
  const current = steps.findIndex((s) => !s.done);
  const fill = (current / (steps.length - 1)) * 100;
  return `<section class="card journey" aria-label="Your path to the first meeting"><div class="journey-head"><h3>Your path to the first meeting</h3><span class="row" style="gap:10px"><button type="button" class="link small story-replay" data-story>${icon("play", "sm")}How Sprinto works</button><span class="meta">Step ${current + 1} of ${steps.length}</span></span></div>
    <div class="journey-steps" style="--fill:${fill}%"><div class="path-track"><span class="path-fill anim"></span></div><ol>${steps.map((s, i) => `<li class="${s.done ? "done" : i === current ? "current" : ""}" style="--i:${i}">
    <span class="dot">${s.done ? icon("check", "sm") : i + 1}</span><div class="title">${s.title}</div><div class="sub">${esc(s.text)}</div>
    ${i === current ? `<a class="btn sm primary" href="${s.href}">${s.cta}</a>` : ""}</li>`).join("")}</ol></div></section>`;
}

// ------------------------------------------------------------------ Discovery
async function pageDiscovery(main, r) {
  const tab = r.query.tab || "find";
  main.innerHTML = page(head("Discovery", "Find new companies or add your own. Each one is researched and checked against your rules in the background."),
    `<div class="grid-2">
      <div class="stack">
        <div class="card"><div class="card-head"><div class="seg ways" role="tablist" aria-label="How to add companies">
          ${[["find", "Find companies", "search"], ["paste", "Paste websites", "globe"], ["csv", "Upload CSV", "upload"], ["news", "Read the news", "news"], ["demo", "Demo companies", "company"]].map(([k, l, ic]) => `<button role="tab" aria-selected="${tab === k}" class="${tab === k ? "active" : ""}" data-tab="${k}">${pic(ic)}<span>${l}</span></button>`).join("")}
        </div></div><div class="card-body" id="disc-body"></div></div>
        <div id="import-result"></div>
      </div>
      <div class="card"><div class="card-head"><h3>Your searches and imports</h3></div><div id="runs">${skeleton(3)}</div></div>
    </div>`);
  $$("[data-tab]").forEach((b) => b.onclick = () => { location.hash = `#/discovery?tab=${b.dataset.tab}`; });
  const body = $("#disc-body");
  const showResult = (res) => {
    const lines = [...res.duplicates.map((d) => `<li><span class="mono">${esc(d.value)}</span>: ${esc(d.reason)}${d.company_id ? ` · <a class="link" href="#/company/${d.company_id}">open</a>` : ""}</li>`),
      ...res.invalid.map((d) => `<li><span class="mono">${esc(d.value || "(empty)")}</span>: ${esc(d.reason)}</li>`)];
    $("#import-result").innerHTML = `<div class="notice ${res.created.length ? "ok" : "warn"}">${icon(res.created.length ? "check" : "info")}<div>
      <b>${plural(res.created.length, "company")} added</b>${res.created.length ? ", research has started" : ""}.${res.duplicates.length ? ` ${res.duplicates.length} already in your pipeline.` : ""}${res.invalid.length ? ` ${res.invalid.length} could not be read as a website.` : ""}
      ${lines.length ? `<ul style="margin:6px 0 0;padding-left:18px">${lines.join("")}</ul>` : ""}</div></div>`;
    loadRuns();
  };
  const step = (n, title, inner) => `<section class="fp-s"><span class="fp-no">${n}</span><div><div class="fp-h"><h4>${title}</h4></div>${inner}</div></section>`;
  const bigBtn = (label, ic, off = false) => `<button class="btn primary big3d" id="go"${off ? " disabled" : ""}>${icon(ic)}<span>${label}</span></button>`;
  if (tab === "find") {
    // Find companies: the rubric decides what to look for; funding news supplies names; the pipeline scores them.
    const [plan, set] = await Promise.all([api("GET", "/api/discovery/find/plan"), api("GET", "/api/settings")]);
    let runId = state.finderRun || (await api("GET", "/api/discovery/find/latest"))?.run_id || null;
    const must = plan.criteria.every((c) => c.required), top = Math.max(1, ...plan.criteria.map((c) => c.weight));
    const SRC_SAY = { techcrunch: "Funding news as it is published", google_news: "Searches built from your rules" };
    body.innerHTML = `<div class="fp"><p class="fp-lead">Finds companies that just raised money, checks each one against your rules, and writes to the best 3.</p>
        <section class="fp-s"><span class="fp-no">1</span><div><div class="fp-h"><h4>Who counts as a good fit</h4><a class="btn sm" href="#/settings">Change rules</a></div>
          <p>${esc(plan.stages.length ? plan.stages.join(", ") : "Any funding stage")}. A company needs <b>${plan.threshold} of 100 points</b>${must ? ", and every rule below is a must-have" : ""}.</p>
          <ul class="fp-rules">${plan.criteria.map((c) => `<li><span>${esc(c.label)}${c.required && !must ? " <em>must-have</em>" : ""}</span><b>${c.weight}</b><i class="rod" style="--v:${(100 * c.weight) / top}%"></i></li>`).join("")}</ul></div></section>
        <section class="fp-s"><span class="fp-no">2</span><div><div class="fp-h"><h4>Where it looks</h4></div>
          <ul class="fp-src">${plan.sources.map((x) => `<li class="${x.status}">${pic("news", x.status === "ready" ? "good" : "", { brand: x.key })}<div><b>${esc(x.label)}</b><span>${x.status === "ready" ? esc(SRC_SAY[x.key] || x.note) : `Needs a paid login, so it isn't read. <a class="link" href="#/discovery?tab=csv">Upload a list from it</a>`}</span></div></li>`).join("")}</ul></div></section>
        <section class="fp-s"><span class="fp-no">3</span><div><div class="fp-h"><h4>How many to keep</h4></div>
          <div class="fp-n" role="group" aria-label="How many to keep">${[5, 10, 15, 20].map((n) => `<button type="button" class="key${n === 10 ? " on" : ""}" data-keep="${n}" aria-pressed="${n === 10}">${n}</button>`).join("")}<input class="key" id="fk" type="number" inputmode="numeric" min="1" max="${plan.max_keep}" step="1" placeholder="Other" aria-label="Your own number, 1 to ${plan.max_keep}" aria-describedby="fk-say"></div><p class="fp-say" id="fk-say" aria-live="polite">Or type your own number, up to ${plan.max_keep}.</p>
          <button class="btn primary big3d" id="find-go">${icon("search")}<span>Find 10 companies</span></button>
          <p class="fp-note">${icon("shield", "sm")}<span>Takes about a minute, longer for bigger numbers. No email goes out: you review every company first.</span></p></div></section>
        <section class="fp-s"><span class="fp-no">4</span><div><div class="fp-h"><h4>Or let it search by itself</h4><button type="button" class="lr-sw" role="switch" id="mo" aria-checked="${set.controls.morning_on}" aria-label="Search every weekday morning"><span>${set.controls.morning_on ? "On" : "Off"}</span><i></i></button></div>
          <p>Every weekday at about ${esc(set.controls.morning_time)} IST, up to ${set.controls.morning_limit} new companies.${set.hunter_live ? " Looking up their emails uses your Hunter.io credits." : ""}</p>${set.morning_ready ? "" : '<p class="fp-say">On this website it also needs a CRON_SECRET in your Vercel settings before it can start.</p>'}</div></section></div>`;
    $("#mo").onclick = (e) => { const b = e.currentTarget, on = b.getAttribute("aria-checked") !== "true"; b.disabled = true;
      api("PUT", "/api/settings", { controls: { morning_on: on } }).then(() => { b.setAttribute("aria-checked", on); b.firstElementChild.textContent = on ? "On" : "Off"; toast(on ? "Sprinto searches every weekday morning" : "Morning search is off"); }, (x) => toast(x.message, "error")).finally(() => { b.disabled = false; }); };
    let keep = 10;
    const own = $("#fk"), setKeep = (n, typed) => {
      const ok = Number.isInteger(n) && n >= 1 && n <= plan.max_keep; keep = ok ? n : null;
      $$("[data-keep]").forEach((x) => { const on = !typed && +x.dataset.keep === n; x.classList.toggle("on", on); x.setAttribute("aria-pressed", on); });
      own.classList.toggle("on", typed && ok); own.setAttribute("aria-invalid", !!typed && !ok); if (!typed) own.value = "";
      $("#fk-say").textContent = ok ? (typed ? `Keeping the best ${n}.` : `Or type your own number, up to ${plan.max_keep}.`) : `Enter a whole number from 1 to ${plan.max_keep}.`; $("#fk-say").classList.toggle("bad", !ok);
      $("#find-go").disabled = !ok; $("#find-go span").textContent = ok ? `Find ${n === 1 ? "1 company" : `${n} companies`}` : "Choose how many first";
    };
    $$("[data-keep]").forEach((b) => b.onclick = () => setKeep(+b.dataset.keep));
    own.oninput = () => (own.value === "" && !own.validity.badInput ? setKeep(10) : setKeep(Number(own.value || NaN), true));
    own.onkeydown = (e) => { if (e.key === "Enter" && keep) $("#find-go").click(); };
    const showFind = async () => {
      const el = $("#import-result"); if (!el) return;
      if (!runId) { el.innerHTML = ""; return; }
      let f; try { f = await api("GET", `/api/discovery/find/${runId}`); } catch { el.innerHTML = ""; return; }
      const sm = f.summary || {}, running = f.status === "running", sk = sm.skipped || {};
      const stepsDone = f.tasks_total ? Math.round((100 * (f.tasks_total - f.tasks_active)) / f.tasks_total) : 0;
      const found = f.companies.filter((c) => c.icp_decision === "qualified").length;
      const target = f.limit;
      const head = running ? `<div class="row" style="gap:10px"><span class="spinner"></span><b>${esc(sm.phase || "Working")}</b></div>
          <div class="find-meter"><div class="progress live"><span style="width:${Math.min(100, (100 * found) / target)}%"></span></div><b>${found}</b> of ${target} found${sm.rounds ? ` · round ${sm.rounds}` : ""}</div>
          ${f.tasks_total ? `<div class="small faint" style="margin-top:4px">${f.tasks_total - f.tasks_active} of ${f.tasks_total} research steps done</div>` : ""}
          <div class="small faint" style="margin-top:4px">It keeps searching new feeds and industries until it has ${target} companies that fit your rules. Then it writes to the best 3.</div>`
        : sm.error ? `<div class="notice error">${icon("alert")}<div><b>The search stopped.</b> ${esc(sm.error)}</div></div>`
        : sm.reached || found >= target ? `<b>Found ${Math.min(found, target)} of ${target} companies that fit your rules</b> <span class="muted">in ${sm.rounds || 1} ${(sm.rounds || 1) === 1 ? "round" : "rounds"}. Emails are written for the top ${sm.shortlisted ?? 3} only${sm.shortlisted && found > sm.shortlisted ? `; ${found - sm.shortlisted} more qualified companies have a Find contact button.` : "."}</span>`
        : `<b>Found ${found} of ${target} after ${sm.rounds || 1} rounds.</b> <span class="muted">The feeds have no more matching companies right now. Run it again later for fresh headlines, or loosen the rules in Settings.</span>`;
      const row = (c) => `<a class="witem find-row" href="#/company/${c.id}">${face({ name: c.name }, "avatar")}
          <div style="min-width:0"><div class="title">${esc(c.name)}</div><div class="sub">${esc(c.domain)}${c.source_detail ? ` · ${esc(c.source_detail.split(". Website")[0])}` : ""}</div></div>
          <div class="fr-side">${c.icp_score != null ? scoreCell(c.icp_score, `co${c.id}`) : running ? pending("An agent is scoring this company") : '<span class="small faint">Not scored</span>'}${c.icp_decision ? statusPill(c.icp_decision === "qualified" ? "sent" : c.icp_decision === "needs_review" ? "needs_review" : "disqualified", { qualified: "Qualified", disqualified: "Not a fit", needs_review: "Needs review" }[c.icp_decision]) : ""}</div></a>`;
      const best = f.companies.filter((c) => c.icp_decision === "qualified").slice(0, f.limit);
      const bestIds = new Set(best.map((c) => c.id));
      const others = f.companies.filter((c) => !bestIds.has(c.id));
      // the search as a live pipeline: each step's count, the step working right now marked and sweeping
      const phase = (sm.phase || "").toLowerCase();
      const nowAt = !running ? -1 : /email/.test(phase) ? 4 : /scor|research/.test(phase) ? 2 : /website/.test(phase) ? 1 : 0;
      const scored = f.companies.filter((c) => c.icp_score != null).length;
      const steps = [["Headlines read", sm.headlines || 0], ["Websites matched", sm.resolved || 0], ["Researched & scored", scored],
        ["Qualified", found, `of ${target}`], ["Emails looked up", sm.shortlisted || 0]];
      const strip = running ? `<ol class="search-strip" aria-label="Search progress">${steps.map(([l, n, of], i) => `<li class="${i === nowAt ? "now" : i < nowAt || !running ? "done" : ""}">
          <b data-cnt="fs-${runId}-${i}">${n}</b>${of ? `<small>${of}</small>` : ""}<span>${l}</span>${i === nowAt ? '<i class="fill-pending" aria-hidden="true"></i>' : ""}</li>`).join("")}</ol>` : "";
      // the live picture of the search sits above the result and persists across refreshes, so dots glide, never jump
      if (sm.headlines || running) {
        let sky = $("#find-sky");
        if (!sky || !state.finderSky) { sky?.remove(); sky = document.createElement("div"); sky.id = "find-sky"; sky.className = "card find-sky"; el.before(sky); state.finderSky = mountFinderSky(sky); }
        state.finderSky.update({ read: sm.headlines || 0, matched: sm.resolved || 0, qualified: found, sorting: nowAt >= 2, live: running, companies: best });
      }
      el.innerHTML = `<div class="card find-result"><div class="card-body">${head}${strip}
        ${sk.outside_stage || sk.already_known || sk.unresolved ? `<div class="small muted" style="margin-top:8px">Left out: ${[sk.outside_stage && `${sk.outside_stage} outside your funding stage`, sk.already_known && `${sk.already_known} already in your pipeline`, sk.unresolved && `${sk.unresolved} with no website we could verify`].filter(Boolean).join(", ")}.</div>` : ""}</div>
        ${best.length ? `<div class="find-h">Best matches <span class="faint">${best.length}</span></div><div class="wlist" style="padding:0 8px 8px">${best.map(row).join("")}</div>` : ""}
        ${others.length ? `<details class="find-others"${best.length ? "" : " open"}><summary>${best.length ? "Other companies checked" : "Companies checked"} <span class="faint">${others.length}</span></summary><div class="wlist" style="padding:0 8px 8px">${others.map(row).join("")}</div></details>` : ""}
        ${running || !f.has_report ? "" : `<div class="card-body pv-see"><button type="button" class="btn k3" data-report="${runId}">${icon("list", "sm")}What happened to every company</button></div>`}
        ${!running && f.companies.length ? `<div class="card-body" style="border-top:1px solid var(--border)"><span class="small faint">Check each website is the right company: names can be shared. The headline under each name shows where it came from.</span></div>` : ""}</div>`;
      $$("[data-report]", el).forEach((b) => b.onclick = () => withBusy(b, () => searchReport(+b.dataset.report)));
      state.finderRunning = running;
      clearTimeout(state.finderTimer);
      if (running) state.finderTimer = setTimeout(() => { if (location.hash.startsWith("#/discovery") && $("#import-result")) showFind(); }, 1000);
    };
    $("#find-go").onclick = (e) => withBusy(e.currentTarget, async () => {
      const res = await api("POST", "/api/discovery/find", { limit: keep });
      runId = state.finderRun = res.run_id; toast("Searching funding news. You can leave this page; the search keeps running."); await showFind(); loadRuns();
    });
    await showFind();
    const baseLive = () => { loadRuns(); };
    state.live = async () => { if (state.finderRunning || agentsBusy()) { await showFind(); baseLive(); } };
  } else if (tab === "paste") {
    body.innerHTML = `<div class="fp"><p class="fp-lead">Already have a list? Paste 10 websites, for example. The agents read every one, score it, and write an email for the best 3.</p>
      ${step(1, '<label for="urls">Paste the websites</label>', `<textarea id="urls" class="textarea" rows="7" placeholder="acme.com&#10;https://www.example.io&#10;northwind.co" aria-describedby="urls-say"></textarea><p class="fp-say" id="urls-say" aria-live="polite">One on each line, or separated by commas.</p>`)}
      ${step(2, "Start the research", `${bigBtn("Research these companies", "play", true)}<p class="fp-note">${icon("shield", "sm")}<span>Duplicates and broken links are skipped and listed for you. No email goes out until you press send.</span></p>`)}</div>`;
    $("#go").onclick = (e) => withBusy(e.currentTarget, async () => {
      const text = $("#urls").value.trim();
      if (!text) { $("#urls").classList.add("invalid"); throw new Error("Enter at least one company website"); }
      const res = await api("POST", "/api/discovery/import", { text });
      $("#urls").value = ""; $("#urls").oninput({ target: $("#urls") }); showResult(res);
    });
    $("#urls").oninput = (e) => { e.target.classList.remove("invalid"); const n = e.target.value.split(/[\s,;]+/).filter(Boolean).length;
      $("#go").disabled = !n; $("#go span").textContent = n ? `Research ${n === 1 ? "1 company" : `${n} companies`}` : "Research these companies"; $("#urls-say").textContent = n ? `${plural(n, "website")} pasted.` : "One on each line, or separated by commas."; };
  } else if (tab === "csv") {
    body.innerHTML = `<div class="fp"><p class="fp-lead">Have a spreadsheet of companies? Save it as CSV and drop it here.</p>
      ${step(1, "Choose the file", `<div class="fp-drop">${pic("upload")}<div><b id="csv-name">Drop your CSV here, or click to choose</b><span>It needs a column called website, url or domain. A name column is optional.</span></div><input id="csv" type="file" accept=".csv,text/csv" aria-label="Choose a CSV file"></div>`)}
      ${step(2, "Start the research", `${bigBtn("Upload and research", "play", true)}<p class="fp-note">${icon("shield", "sm")}<span>Duplicates and broken links are skipped and listed for you. No email goes out until you press send.</span></p>`)}</div>`;
    $("#csv").onchange = (e) => { $("#csv-name").textContent = e.target.files[0]?.name || "Drop your CSV here, or click to choose"; $(".fp-drop").classList.toggle("has", !!e.target.files.length); $("#go").disabled = !e.target.files.length; };
    $("#go").onclick = (e) => withBusy(e.currentTarget, async () => {
      const fd = new FormData(); fd.append("file", $("#csv").files[0]);
      showResult(await api("POST", "/api/discovery/csv", fd));
    });
  } else if (tab === "news") {
    const feeds = await api("GET", "/api/discovery/feeds");
    const FEED_SAY = { google_news: ["Google News", "Search for what you want"], techcrunch: ["TechCrunch", "Its latest funding stories"] };
    let feed = feeds[0].key;
    body.innerHTML = `<div class="fp"><p class="fp-lead">Read funding news yourself and pick the companies you like. Want it done for you? Use <a class="link" href="#/discovery?tab=find">Find companies</a>.</p>
      ${step(1, "Choose where to read", `<div class="fp-pick" role="group" aria-label="News source">${feeds.map((f) => { const [t, s] = FEED_SAY[f.key] || [f.label, ""]; return `<button type="button" class="di${f.key === feed ? " selected" : ""}" data-feed="${f.key}" aria-pressed="${f.key === feed}">${pic(f.default_query ? "search" : "news")}<span class="di-t"><b>${esc(t)}</b><small>${esc(s)}</small></span></button>`; }).join("")}</div>`)}
      ${step(2, "Get the headlines", `<div id="q-field"><label class="fp-lab" for="q">Search for</label><input id="q" class="input" value="${esc(feeds[0].default_query || "")}"></div>${bigBtn("Get headlines", "refresh")}`)}
      ${step(3, 'Pick the companies you like <span class="n3" id="cand-n"></span>', '<div id="cands"></div>')}</div>`;
    $$("[data-feed]").forEach((b) => b.onclick = () => { feed = b.dataset.feed; $$("[data-feed]").forEach((x) => { x.classList.toggle("selected", x === b); x.setAttribute("aria-pressed", x === b); }); $("#q-field").classList.toggle("hide", !feeds.find((f) => f.key === feed).default_query); });
    const loadCands = async () => {
      const cands = await api("GET", "/api/discovery/candidates");
      $("#cand-n").textContent = cands.length || "";
      $("#cands").innerHTML = cands.length ? `<p>Type the company's website and add it. Research starts right away.</p><div class="cands">${cands.map((c) => `<article class="cand"><div class="cand-h">${face({ name: c.name || "?" }, "avatar")}<div><b>${esc(c.name || "Company name not clear")}</b><a class="link" href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.headline)} ${icon("external", "sm")}</a></div></div>
        <div class="cand-a"><input class="input" placeholder="website, like acme.com" aria-label="Website of ${esc(c.name || "this company")}" data-domain="${c.id}"><button class="btn primary" data-add="${c.id}">Add</button><button class="btn" data-dismiss="${c.id}">Skip</button></div></article>`).join("")}</div>`
        : '<p class="fp-empty">Headlines you fetch appear here, each with the company it is about. You decide which ones to add.</p>';
      $$("[data-add]").forEach((b) => b.onclick = () => withBusy(b, async () => {
        const domain = $(`[data-domain="${b.dataset.add}"]`).value.trim();
        if (!domain) throw new Error("Enter the company's domain first");
        showResult(await api("POST", `/api/discovery/candidates/${b.dataset.add}/add`, { domain })); loadCands();
      }));
      $$("[data-dismiss]").forEach((b) => b.onclick = () => openMenu(b, [{ hint: "Why skip it? The reason is kept in Agent activity." },
        ...["Not our ICP", "Wrong company", "Too early", "Already talking to them", "Other"].map((reason) => ({ label: reason, onClick: () => dismissCand(b, reason) }))]));
      const dismissCand = (b, reason) => withBusy(b, async () => {
        const cid = b.dataset.dismiss;
        await api("POST", `/api/discovery/candidates/${cid}/dismiss`, { reason }); loadCands();
        toast("Headline dismissed", "ok", { label: "Undo", undo: async () => { await api("POST", `/api/discovery/candidates/${cid}/restore`); toast("Headline restored"); loadCands(); } });
      });
    };
    $("#go").onclick = (e) => withBusy(e.currentTarget, async () => {
      const res = await api("POST", "/api/discovery/feeds", { feed, query: $("#q").value });
      toast(`${res.items} headlines read, ${res.new_candidates} new candidates`); loadCands();
    });
    loadCands();
  } else {
    body.innerHTML = `<div class="fp"><p class="fp-lead">See the whole journey safely, with ten made-up companies.</p>
      ${step(1, "They go through every step", "<p>Research, fit check, contact and email, by the same agents that handle real companies.</p>")}
      ${step(2, "Nothing real happens", `<p>Their websites, contacts, emails and calendar are simulated, and each one is marked <span class="tag demo">Demo</span>.</p>`)}
      ${step(3, "Load them", bigBtn("Load 10 demo companies", "play"))}</div>`;
    $("#go").onclick = (e) => withBusy(e.currentTarget, async () => showResult(await api("POST", "/api/discovery/demo")));
  }

  async function loadRuns() {
    const runs = (await api("GET", "/api/runs?limit=30")).filter((x) => x.kind === "discovery").slice(0, 12);
    const el = $("#runs"); if (!el) return;
    const rows = runs.map((run, idx) => runCard(run, idx === 0 || run.status === "running"));
    el.innerHTML = runs.length ? `<div class="runs">${rows.slice(0, 4).join("")}${rows.length > 4 ? `<details class="runs-more"><summary class="btn sm">Show ${rows.length - 4} older</summary><div class="runs">${rows.slice(4).join("")}</div></details>` : ""}</div>`
      : empty({ ic: "play", title: "Nothing here yet", text: "Every search or import shows up here with what came out of it." });
    $$("[data-report]", el).forEach((b) => b.onclick = () => withBusy(b, () => searchReport(+b.dataset.report)));
    $$("[data-cancel]").forEach((b) => b.onclick = () => withBusy(b, async () => {
      const res = await api("POST", `/api/runs/${b.dataset.cancel}/cancel`); toast(`Search stopped. ${plural(res.cancelled_tasks, "waiting step")} cancelled`); loadRuns();
    }));
    return runs;
  }
  await loadRuns();
  if (tab !== "find") state.live = async () => { if (agentsBusy()) await loadRuns(); };
}

// One search or import: where it came from, and where its companies are now, as one glass tube split by outcome.
const RUN_FROM = { finder: ["Search of funding news", "search"], demo: ["Demo companies", "company"], manual: ["Websites you pasted", "edit"], csv: ["CSV upload", "upload"] };
function runCard(run, open) {
  const cs = run.companies, n = (set) => cs.filter((c) => set.includes(c.status)).length, running = run.status === "running";
  const ready = n(["awaiting_approval", "approved"]), no = n(["disqualified", "closed_lost", "opted_out"]), you = n(["needs_review", "contact_missing", "failed", "cancelled", "rejected"]), on = cs.length - ready - no - you;
  const parts = [["ready", ready, "ready to review"], ["on", on, running ? "being checked" : "further along"], ["you", you, you === 1 ? "needs a decision" : "need a decision"], ["no", no, "not a fit"]].filter((p) => p[1]);
  const [name, ic] = RUN_FROM[run.source] || [run.source.replace(/^./, (x) => x.toUpperCase()), "plus"], failed = run.tasks.failed || 0;
  const tube = running ? `<span class="rt live"><i class="on" style="flex:${Math.max(3, run.progress * 100)}"></i><i class="gap" style="flex:${100 - run.progress * 100}"></i></span>`
    : cs.length ? `<span class="rt" role="img" aria-label="${parts.map((p) => `${p[1]} ${p[2]}`).join(", ")}">${parts.map((p) => `<i class="${p[0]}" style="flex:${p[1]}"></i>`).join("")}</span>` : "";
  return `<details class="run"${open ? " open" : ""}><summary>${pic(running ? "refresh" : ic, "", { spin: running })}
      <span class="run-t"><b>${running ? "Searching now" : cs.length ? plural(cs.length, "company") : "No new companies"}</b><small>${esc(name)}, ${relTime(run.created_at)}${run.status === "cancelled" ? ", stopped by you" : ""}</small></span>${icon("chevron", "sm")}${tube}${parts.length ? `<span class="run-l">${parts.map((p) => `<span class="${p[0]}"><b>${p[1]}</b> ${p[2]}</span>`).join("")}</span>` : ""}</summary>
    <div class="run-b">${running ? `<p>${run.done} of ${run.total} steps done.</p>` : ""}
      <div class="run-a">${run.has_report && !running ? `<button type="button" class="btn sm" data-report="${run.id}">${icon("list", "sm")}What happened to each</button>` : ""}${running ? `<button class="btn sm danger" data-cancel="${run.id}">${icon("stop", "sm")}Stop</button>` : ""}${ready ? `<a class="btn sm primary" href="#/approvals">Review emails</a>` : ""}${you ? `<a class="btn sm" href="#/pipeline?status=needs_review,contact_missing,failed,rejected,cancelled">Make decisions</a>` : ""}</div>
      ${cs.length ? `<details class="run-list"><summary>See the ${cs.length === 1 ? "company" : `${cs.length} companies`}</summary><div class="list">${cs.map((c) => `<a class="list-item click" href="#/company/${c.id}">${face({ name: c.name }, "face")}<span class="grow truncate">${esc(c.name)}</span>${statusPill(c.status, c.status_label)}</a>`).join("")}</div></details>` : ""}
      ${failed && !running ? `<p class="run-w">${icon("alert", "sm")}<span>${failed} of ${run.total} steps didn't finish. <a class="link" href="#/activity?show=failed">See which</a></span></p>` : ""}</div></details>`;
}

// ------------------------------------------------------------------ Pipeline
const STATUS_FILTERS = [
  ["", "All"], ["new,researching,qualifying,finding_contact,drafting", "In progress"], ["awaiting_approval,approved", "Waiting on you"],
  ["sent,replied,meeting_pending,nurture,follow_up_due", "Contacted"], ["meeting_booked", "Meetings"],
  ["needs_review,contact_missing,failed,rejected,cancelled", "Needs attention"], ["disqualified,closed_lost,opted_out", "Not a fit"],
];
async function pagePipeline(main, r) {
  const q = { q: r.query.q || "", status: r.query.status || "", sort: r.query.sort || "recent" };
  main.innerHTML = page(head("Pipeline", "Every company the agent is working on, where it stands, and what happens next.", `<a class="btn primary" href="#/discovery">${icon("plus")}Import companies</a>`),
    `<div class="filterbar"><span class="label">${icon("filter", "sm")}Filters</span>
      <div class="search">${icon("search")}<input id="q" class="input" placeholder="Search companies or domains" value="${esc(q.q)}" aria-label="Search"></div>
      <select id="sort" class="select inline" aria-label="Sort">${[["recent", "Recent activity"], ["score", "ICP score"], ["name", "Name"], ["status", "Stage"]].map(([v, l]) => `<option value="${v}" ${q.sort === v ? "selected" : ""}>Sort: ${l}</option>`).join("")}</select>
      <span class="count-note" id="count"></span>
      <div class="seg view-seg" role="group" aria-label="View"><button type="button" data-view="board">${icon("columns", "sm")}Board</button><button type="button" data-view="table">${icon("list", "sm")}Table</button></div></div>
    <div id="board-host"></div><div id="table-host">
    <div class="stage-bar" id="stage-bar" role="group" aria-label="Companies by stage"></div>
    <section class="card work">
      <div class="work-head"><h3 id="tab-title">All companies</h3></div><div id="triage"></div><div class="table-wrap pipe-scroll" id="table" style="padding:0 8px 8px">${skeleton(6)}</div></section></div>`);
  // The board is for moving companies along, the table for searching and sorting. A stage filter opens the table.
  let view = q.status || r.query.sort || smallScreen() ? "table" : localStorage.getItem("sprinto.pipeView") || "board";
  const load = async () => {
    const params = new URLSearchParams({ sort: q.sort }); if (q.q) params.set("q", q.q); if (view === "board") params.set("moves", "true");
    const all = await api("GET", `/api/companies?${params}`);
    $$("[data-view]").forEach((b) => { b.classList.toggle("active", b.dataset.view === view); b.setAttribute("aria-pressed", b.dataset.view === view); });
    $("#sort").hidden = $("#table-host").hidden = view === "board"; $("#board-host").hidden = view !== "board"; main.firstElementChild.classList.toggle("wide", view === "board");
    if (view === "board") { $("#count").textContent = plural(all.length, "company"); return drawBoard($("#board-host"), all, load); }
    const inGroup = (c, v) => !v || v.split(",").includes(c.status);
    const rows = all.filter((c) => inGroup(c, q.status));
    // how the whole pipeline splits across stages; each segment filters to that stage
    const TONES = ["#8468e0", "#3f7df0", "#2a9db0", "#23a86f", "#e59a2c", "#7c90b5"];
    const groups = [{ v: "", l: "All companies", n: all.length, c: "#5b86c9" }, ...STATUS_FILTERS.slice(1).map(([v, l], i) => ({ v, l, n: all.filter((c) => inGroup(c, v)).length, c: TONES[i] })).filter((g) => g.n)];
    $("#stage-bar").innerHTML = all.length ? groups.map((g) => `<button type="button" class="col3${q.status === g.v ? " on" : ""}" style="--t:${g.c};--r:${(g.n / all.length).toFixed(3)}" data-st="${g.v}" aria-pressed="${q.status === g.v}">
        <span class="c3-w" aria-hidden="true"><i></i></span><b>${g.n}</b><span>${g.l}</span></button>`).join("") : "";
    // Needs attention: why, grouped, with the one bulk action that is free and safe (retry failed research)
    const NEED = { contact_missing: ["No decision-maker found", "Add a contact by hand, or check the company on its page"], needs_review: ["Needs your call", "Not enough public information to score it"],
      failed: ["A step failed", "Usually a website that blocked the research"], rejected: ["Draft rejected", "Regenerate or edit from the company page"], cancelled: ["Run cancelled", "Resume from the company page"] };
    const attn = q.status === STATUS_FILTERS[5][0] ? Object.entries(NEED).map(([s, [t, why]]) => ({ s, t, why, n: rows.filter((c) => c.status === s).length })).filter((x) => x.n) : [];
    $("#triage").innerHTML = attn.length ? `<div class="triage">${attn.map((x) => `<div class="tri"><b>${x.n}</b><div><div class="tri-t">${x.t}</div><div class="small faint">${x.why}</div></div>
        ${x.s === "failed" ? `<button class="btn sm" id="retry-failed">Retry all ${x.n}</button>` : ""}</div>`).join("")}</div>` : "";
    $("#retry-failed")?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
      const failed = rows.filter((c) => c.status === "failed"); let ok = 0;
      for (const c of failed) { try { await api("POST", `/api/companies/${c.id}/resume`, {}); ok++; } catch { /* reported below */ } }
      toast(`Retrying ${plural(ok, "company")}${ok < failed.length ? `; ${failed.length - ok} could not be retried` : ""}`); load();
    }));
    $$("[data-st]").forEach((b) => b.onclick = () => { q.status = q.status === b.dataset.st ? "" : b.dataset.st; sync(); });
    $("#tab-title").textContent = q.status ? STATUS_FILTERS.find(([v]) => v === q.status)?.[1] || "Companies" : "All companies";
    $("#count").textContent = plural(rows.length, "company");
    $("#table").innerHTML = rows.length ? `<table class="table"><thead><tr>
      <th class="sortable" data-sort="name">Company</th><th class="sortable" data-sort="status">Stage · next action</th><th class="sortable" data-sort="score">ICP score</th><th class="col-opt">Funding</th><th>Decision-maker</th><th class="sortable" data-sort="recent">Last activity</th></tr></thead><tbody>
      ${rows.map((c) => `<tr class="click" data-id="${c.id}" tabindex="0">
        <td><div class="primary-cell co-name">${esc(c.name)} ${demoTag(c)}</div><div class="sub-cell">${esc(c.domain)}</div>${c.why_now ? `<div class="why-now" title="${esc(`Why now: ${c.why_now.claim} (${pagePath(c.why_now.source_url) || "their site"})`)}">${icon("sparkle", "sm")}<span>${esc(c.why_now.claim)}</span></div>` : ""}</td>
        <td><div class="stage-cell">${statusPill(c.status, c.status_label)}${miniPath(c)}</div><div class="sub-cell truncate" style="max-width:260px;margin-top:4px" title="${esc(c.status === "failed" && c.last_error ? c.last_error : c.next_action || "")}">${c.status === "failed" && c.last_error ? `<span style="color:var(--red)">${esc(c.last_error)}</span>` : esc(c.next_action || "")}</div></td><td>${c.icp_score == null && isWorking(c) ? pending("An agent is scoring this company") : scoreCell(c.icp_score, `co${c.id}`)}</td>
        <td class="nowrap col-opt">${c.funding_stage ? esc(c.funding_stage) : '<span class="faint">—</span>'}</td>
        <td>${c.contact ? `<div class="nowrap">${esc(c.contact.name)}</div><div class="sub-cell truncate" style="max-width:190px">${esc(c.contact.title)}</div>` : c.status === "finding_contact" && agentsRunning() ? pending("An agent is finding the decision-maker") : '<span class="faint">—</span>'}</td>
        <td class="faint small nowrap">${relTime(c.last_activity_at)}</td></tr>`).join("")}
      </tbody></table>` : empty({ ic: "search", title: q.q || q.status ? "No matching companies" : "No companies yet", text: q.q || q.status ? "Try a different search or stage filter." : "Import company websites to start.", actions: q.q || q.status ? '<button class="btn" id="clear">Clear filters</button>' : `<a class="btn primary" href="#/discovery">Import companies</a>` });
    $$("tr[data-id]").forEach((tr) => { tr.onclick = () => location.hash = `#/company/${tr.dataset.id}`; tr.onkeydown = (e) => { if (e.key === "Enter") tr.click(); }; });
    $$("th[data-sort]").forEach((th) => th.onclick = () => { q.sort = th.dataset.sort; $("#sort").value = q.sort; sync(); });
    $("#clear")?.addEventListener("click", () => { q.q = ""; q.status = ""; $("#q").value = ""; sync(); });
  };
  const sync = () => { history.replaceState(null, "", `#/pipeline?${new URLSearchParams(Object.entries(q).filter(([, v]) => v))}`); load(); };
  $$("[data-view]").forEach((b) => b.onclick = () => { view = b.dataset.view; localStorage.setItem("sprinto.pipeView", view); if (view === "board") q.status = ""; sync(); });
  let t; $("#q").oninput = (e) => { clearTimeout(t); t = setTimeout(() => { q.q = e.target.value.trim(); sync(); }, 220); };
  $("#sort").onchange = (e) => { q.sort = e.target.value; sync(); };
  await load();
  state.live = async () => { if (agentsBusy() && !dragNow && !openPanel && document.activeElement?.id !== "q") await load(); };
}

// ------------------------------------------------------------------ Company workspace
const CAT_LABEL = { saas: "SaaS model", b2b: "B2B", consumer: "Consumer", services: "Services", funding: "Funding", enterprise: "Enterprise", compliance: "Compliance", audit_prep: "Audit in progress", security_review: "Security reviews", hiring: "Security hiring", hiring_sales: "Enterprise sales hiring", expansion: "Expansion", mature_compliance: "Mature GRC", product: "Product", inference: "Inference" };
const pageShort = (u) => { try { const p = new URL(u).pathname.replace(/\/$/, ""); return p ? p.split("/").pop() : "home"; } catch { return ""; } };
const sitePage = (u) => { const p = pageShort(u).replace(/[-_]+/g, " ").replace(/\.\w+$/, ""); return p.length > 24 || !p ? "Their website" : `${p[0].toUpperCase()}${p.slice(1)} page`; };
const pagePath = (u) => { try { const x = new URL(u); return x.host + (x.pathname === "/" ? "" : x.pathname); } catch { return u || ""; } };

// the points of the person who gets the email, rule by rule
const whoScore = (s) => `<details class="how3 who3"><summary><span>${s.total} of 100 points${s.total >= s.threshold && s.leads ? "" : s.total < s.threshold ? `, below the ${s.threshold} needed` : ", but not a role that decides"}</span>${icon("chevron", "sm")}</summary><div><ul>${s.rows.map((r) => `<li><b>${esc(r.label)}</b><em>${Math.round(r.points)} of ${Math.round(r.max)}</em><span>${esc(r.why)}</span></li>`).join("")}</ul><a class="link" href="#/settings">See the rubric in Settings</a></div></details>`;

async function pageCompany(main, r) {
  const tab = r.query.tab || "overview";
  const d = await api("GET", `/api/companies/${r.id}`);
  const c = d.company, q = d.qualification;
  const facts = d.evidence.filter((e) => e.kind === "fact"), infs = d.evidence.filter((e) => e.kind === "inference");
  const evById = Object.fromEntries(d.evidence.map((e) => [e.id, e]));
  const primary = d.contacts.find((x) => x.is_primary);
  const pendingDraft = d.drafts.find((x) => x.status === "draft" || x.status === "approved");
  const post = ["sent", "replied", "meeting_pending", "meeting_booked", "nurture", "follow_up_due"].includes(c.status);
  const working = WORKING.has(c.status) || d.tasks.some((t) => t.status === "queued" || t.status === "running");

  const actions = [];
  if (c.status === "failed" || c.status === "cancelled") actions.push(`<button class="btn primary" data-act="resume">${icon("refresh")}Retry ${esc(agentLabel(c.failed_stage || "research"))}</button>`);
  if (c.status === "needs_review" || c.status === "disqualified") actions.push(`<button class="btn ${c.status === "needs_review" ? "primary" : ""}" data-act="qualify">Mark as a fit</button>`);
  if (c.status === "needs_review") actions.push(`<button class="btn" data-act="disqualify">Not a fit</button>`);
  if (c.status === "qualified") actions.push(`<button class="btn primary" data-act="find-contact">${icon("search")}Find contact</button>`);
  if (c.status === "contact_missing") actions.push(`<button class="btn primary" data-act="add-contact">${icon("plus")}Add contact</button>`);
  if (pendingDraft) actions.push(`<a class="btn primary" href="#/approvals?draft=${pendingDraft.id}">${icon("mailcheck")}${pendingDraft.status === "approved" ? "Send approved email" : pendingDraft.kind === "reply" ? "Review reply" : pendingDraft.kind === "follow_up" ? "Review follow-up" : "Review email"}</a>`);
  if (["sent", "follow_up_due", "nurture"].includes(c.status) && !pendingDraft) actions.push(`<button class="btn" data-act="follow-up">Draft follow-up</button>`);
  if (post) actions.push(`<button class="btn" data-act="reply">${icon("inbox")}Simulate reply</button>`);
  actions.push(`<button class="btn" data-act="move">${icon("columns")}Move</button>`);
  actions.push(`<button class="btn icon" data-act="more" aria-label="More actions">${icon("dots")}</button>`);
  // The page's one main action lives in the stage panel, next to the step it completes; the header keeps the rest.
  const pi = actions.findIndex((a) => a.includes("btn primary"));
  let mainAction = pi >= 0 ? actions.splice(pi, 1)[0] : "";
  if (!mainAction && c.status === "meeting_booked") mainAction = `<a class="btn primary" href="#/meetings">${icon("calendar")}See the meeting</a>`;
  if (!mainAction && ["sent", "follow_up_due", "nurture", "replied"].includes(c.status)) mainAction = `<a class="btn primary" href="#/inbox?c=${c.id}">${icon("inbox")}Open conversation</a>`;

  const tabs = [["overview", "Overview"], ["evidence", `Evidence <span class="count">${d.evidence.length}</span>`], ["outreach", `Outreach <span class="count">${d.messages.length + d.drafts.length}</span>`], ["activity", "Activity"]];
  const keys = (h) => h.replace('class="btn"', 'class="btn k3"').replace('class="btn ', 'class="btn k3 ');
  mainAction = keys(mainAction);
  main.innerHTML = page(head(`${esc(c.name)} <span style="vertical-align:middle">${demoTag(c)}</span>`,
    `<a class="link" href="${esc(c.website)}" target="_blank" rel="noopener">${esc(c.domain)} ${icon("external", "sm")}</a>${c.product ? ` · ${esc(c.product)}` : ""}`,
    actions.map(keys).join(""), `<a href="${esc(state.cameFrom || "#/pipeline")}">Back</a> / <span>${esc(c.name)}</span>`),
    `<div class="card deal-card hud"><div class="deal-grid"><div class="deal-visual">${dealStepper(c, working)}</div>
      <div class="deal-info"><div class="row wrap" style="gap:8px">${statusPill(c.status, c.status_label)}
          ${working ? '<span class="small faint row"><span class="spinner" style="width:12px;height:12px"></span>Agent working</span>' : ""}</div>
        <div class="deal-stage">Stage ${pathState(c).i + 1} of ${PATH_STAGES.length} <span>${PATH_STAGES[pathState(c).i]}</span></div>
        <p class="deal-note">${esc(pathState(c).note)}</p>
        ${c.next_action && !/^(wait|none)/i.test(c.next_action) && c.next_action !== pathState(c).note ? `<p class="deal-next">Next: ${esc(c.next_action)}</p>` : ""}
        ${mainAction ? `<div class="deal-cta">${mainAction}</div>` : ""}</div>
      ${whatNext(c, primary)}
      ${q ? (() => { const thr = +((q.rationale || "").match(/(\d+) threshold/) || [])[1] || +state.meta?.icp_threshold || 65, g = Math.round(q.score) - thr;
        return `<div class="deal-score">${ring(q.score, thr, q.decision)}<div class="ring-verdict ${q.decision}">${esc({ qualified: "Qualified", disqualified: "Not a fit", needs_review: "Needs review" }[q.decision] || "")}</div>
          <div class="d-note">${g > 0 ? `<b>${g} above</b> the pass mark of ${thr}` : g ? `<b>${-g} below</b> the pass mark of ${thr}` : `Exactly at the pass mark of ${thr}`}</div></div>`; })() : ""}</div></div>
     ${c.status === "failed" && c.last_error ? `<div class="notice error" style="margin-bottom:16px">${icon("alert")}<div><b>${esc(agentLabel(c.failed_stage))} failed:</b> ${esc(c.last_error)}</div></div>` : ""}
     ${c.opted_out ? `<div class="notice warn" style="margin-bottom:16px">${icon("shield")}<div>This prospect opted out. Sending, follow-ups and scheduling are blocked.</div></div>` : ""}
     <div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" class="${tab === k ? "active" : ""}" data-tab="${k}">${l}</button>`).join("")}</div>
     <div id="tab-body" class="cp"></div>`);
  climbStairs();
  $$("[data-tab]").forEach((b) => b.onclick = () => history.replaceState(null, "", `#/company/${c.id}?tab=${b.dataset.tab}`) || pageCompany(main, { ...r, query: { tab: b.dataset.tab } }));
  const tb = $("#tab-body");

  if (tab === "overview") {
    const crit = q?.criteria || [];
    const thr = +((q?.rationale || "").match(/(\d+) threshold/) || [])[1] || +state.meta?.icp_threshold || 65;
    const day = (iso) => iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" }) : "";
    const WHY = { funding: "news", audit_prep: "doc", hiring_sales: "people", expansion: "globe", security_review: "shield", hiring: "person", compliance: "shield" }, order = Object.keys(WHY);
    const sig = facts.filter((e) => WHY[e.category]).sort((a, b) => order.indexOf(a.category) - order.indexOf(b.category)).slice(0, 4);
    const brief = (c.product || sig.length) ? `<section class="cp-c"><header><h3>Why them, why now</h3></header>${c.product ? `<p class="cp-lead">${esc(c.product)}</p>` : ""}
        ${sig.length ? `<ul class="cp-why">${sig.map((e) => `<li>${pic(WHY[e.category])}<div><b>${esc(e.claim)}</b><a class="link" href="${esc(e.source_url || "#")}" target="_blank" rel="noopener" title="${esc(e.snippet || "")}">${esc(sitePage(e.source_url))} ${icon("external", "sm")}</a></div></li>`).join("")}</ul>` : ""}</section>` : "";
    // the deal's story in time order: what research found, what you sent, what came back, what got booked
    const tl = [
      ...(facts.length ? [{ t: facts.map((e) => e.observed_at).sort()[0], k: "research", what: `Research read their site: ${plural(facts.length, "fact")} found` }] : []),
      ...d.drafts.filter((x) => x.approved_at).map((x) => ({ t: x.approved_at, k: "you", what: `You approved the ${KIND_LABEL[x.kind].toLowerCase()}${x.edited ? " (with edits)" : ""}` })),
      ...d.messages.map((x) => ({ t: x.created_at, k: x.direction === "out" ? "out" : "in", what: x.direction === "out" ? `Email sent: ${x.subject || "(no subject)"}` : `They replied${x.classification ? `: ${CLASS_LABEL[x.classification] || x.classification}` : ""}` })),
      ...d.meetings.map((x) => ({ t: x.start_utc, k: "meet", what: `Intro call ${MEETING_LABEL[x.status]?.toLowerCase() || x.status}: ${fmtIST(x.start_utc)}` })),
    ].filter((x) => x.t).sort((a, b) => new Date(a.t) - new Date(b.t));
    const nowAt = tl.findIndex((x) => new Date(x.t) > new Date());
    const TL = { research: "globe", you: "tick", out: "send", in: "reply", meet: "calendar" };
    const timeline = tl.length ? `<section class="cp-c"><header><h3>What happened so far</h3></header><ol class="cp-tl">${tl.map((x, i) =>
      `${i === nowAt ? '<li class="today"><span>Today</span></li>' : ""}<li class="${new Date(x.t) > new Date() ? "future" : ""}">${pic(TL[x.k])}<span>${esc(x.what)}</span><time>${esc(relTime(x.t))}</time></li>`).join("")}${nowAt < 0 ? '<li class="today"><span>Today</span></li>' : ""}</ol></section>` : "";
    const MARK = { met: ["check", "Met"], partial: ["minus", "Partly met"], not_met: ["x", "Not met"], unknown: ["search", "Not found"] };
    // the agent's reason in one plain sentence: the rules listed under it already say which were met
    const reason = (t) => String(t || "").replace(/\s*(Met|Partly met|Not met|Unknown): .*$/s, "").replace("threshold", "pass mark").replace("Fails a required criterion", "Fails a must-have").replace("of the rubric weight is unknown", "of the score could not be checked");
    const rec = d.crm_record, row = (ic, k, v) => v ? `<li>${pic(ic)}<div><small>${k}</small><span>${v}</span></div></li>` : "";
    const synced = d.crm.slice(0, 3), inside = synced.length && synced.every((x) => x.target === "local" && x.status === "ok");
    tb.innerHTML = `<div class="grid-2"><div class="stack">${brief}
      <section class="cp-c"><header><h3>Fit check</h3>${q ? `<small>${relTime(q.created_at)}</small>` : ""}</header>
        ${q ? `<p class="cp-lead">${q.confidence ? esc(reason(q.rationale)) : "Their website does not say enough to score them."}${q.overridden ? " You decided this one." : ""}</p><p class="cp-say">${q.confidence >= 1 ? "Every rule could be checked on their website." : q.confidence ? `${pct(q.confidence)} of the score could be checked on their website.` : "Open their site, then decide yourself."}</p>
          <div class="cp-crs">${crit.map((cr) => {
            const seen = new Set(), ev = (cr.evidence_ids || []).map((id) => evById[id]).filter((e) => e && !seen.has(e.claim + e.source_url) && seen.add(e.claim + e.source_url)), m = MARK[cr.status] || MARK.unknown;
            return `<details class="cp-cr v-${cr.status}"><summary><i class="cp-m">${icon(m[0], "sm")}</i><span><b>${esc(cr.label)}</b><small>${plural(cr.weight, "point")}${cr.required ? ", must have" : ""}</small></span><em>${m[1]}</em>${icon("chevron", "sm")}</summary>
              <div>${cr.note ? `<p>${esc(cr.note)}</p>` : ""}${ev.length ? `<div class="dlg-pick">${ev.map((e) => `<button type="button" class="key" data-ev="${e.id}" title="${esc(e.snippet || e.claim)}">${esc(e.claim)}</button>`).join("")}</div>` : cr.note ? "" : "<p>Nothing on their website says this.</p>"}</div></details>`; }).join("")}</div>
          ${q.missing?.length ? `<p class="cp-say">What their website does not say counts as not found, never as a no.</p>` : ""}`
        : working ? '<div class="skeleton sk-line"></div><div class="skeleton sk-line" style="width:70%"></div><p class="cp-say">Research and the fit check are running</p>' : '<p class="cp-say">Not checked yet.</p>'}
      </section>${timeline}</div>
      <div class="stack">
        <section class="cp-c"><header><h3>Decision-maker</h3><button type="button" class="btn k3" data-act="add-contact">${icon("plus")}Add</button></header>
          ${primary ? `<div class="cp-who">${face(primary, "avatar")}<div><b>${esc(primary.name)}</b><small>${esc(primary.title)}</small></div></div>
            <ul class="cp-kv">${row("mail", "Email", `${esc(primary.email)} ${emailStatus(primary.email_status)}`)}${row("person", "Profile", primary.profile_url && `<a class="link" href="${esc(primary.profile_url)}" target="_blank" rel="noopener">${esc(pagePath(primary.profile_url))}</a>`)}${row("search", "Found in", `${esc(primary.source)}, ${pct(primary.confidence)} sure`)}</ul>
            ${primary.rationale ? `<p class="cp-say">${esc(primary.rationale.replace(/ — /g, ": "))}</p>` : ""}
            ${primary.score ? whoScore(primary.score) : ""}
            ${d.contacts.length > 1 ? `<h4>Also at ${esc(c.name)}</h4><ul class="cp-also">${d.contacts.filter((x) => !x.is_primary).map((x) => `<li>${face(x, "avatar")}<div><b>${esc(x.name)}</b><small>${esc(x.title)}</small><small>${esc(x.email)}</small>${x.score ? `<small>${x.score.total} of 100 points</small>` : ""}${emailStatus(x.email_status)}</div>${post ? "" : `<button type="button" class="btn k3" data-primary="${x.id}">Write to them</button>`}</li>`).join("")}</ul>` : ""}`
            : `<p class="cp-say">${c.status === "contact_missing" ? (state.meta?.hunter_live ? "Hunter.io has nobody with a usable email here at any level we search: compliance, security, IT, engineering, CTO or CEO. Add the right person yourself." : "No contact found. Add one yourself, or connect Hunter.io in Integrations to search automatically.") : "Not searched yet."}</p>`}
        </section>
        <section class="cp-c"><header><h3>Company record</h3><button type="button" class="btn k3" data-act="crm" title="Save the record to your CRM again">${icon("refresh")}Sync</button></header>
          <ul class="cp-kv">${row("company", "Business", esc(c.business_model || [c.is_b2b == null ? "" : c.is_b2b ? "B2B" : "Not B2B", c.is_saas == null ? "" : c.is_saas ? "SaaS" : "Not SaaS"].filter(Boolean).join(" ") || "Not found"))}${row("news", "Funding", esc(c.funding_stage || "Not found"))}
            ${row("send", "Emails sent", `${rec.emails_sent}${rec.last_reply ? ` ${classPill(rec.last_reply.classification)}` : ""}`)}${row("calendar", "Meeting", rec.meeting && `${fmtIST(rec.meeting.start_utc)}, ${esc((MEETING_LABEL[rec.meeting.status] || rec.meeting.status).toLowerCase())}`)}
            ${row("mailclock", "Follow-up", rec.follow_up_due && fmtDateTime(rec.follow_up_due))}${row("search", "Where it came from", `${esc((c.source_detail || c.source || "").replace(/\.\s*$/, ""))}, ${day(c.created_at)}`)}</ul>
          <p class="cp-say">${!synced.length ? "Not saved to a CRM yet." : inside ? `Saved in Sprinto ${relTime(d.crm[0].created_at)}. No outside CRM is connected.` : `Last saved ${relTime(d.crm[0].created_at)}: ${esc([...new Set(synced.map((x) => `${x.target === "local" ? "Sprinto" : x.target} (${x.status})`))].join(", "))}`}</p></section>
      </div></div>`;
  } else if (tab === "evidence") {
    const filter = r.query.ev || "all";
    const list = filter === "facts" ? facts : filter === "inferences" ? infs : d.evidence;
    tb.innerHTML = `<div class="row between" style="margin-bottom:12px"><div class="seg">${[["all", `All ${d.evidence.length}`], ["facts", `Facts ${facts.length}`], ["inferences", `Inferences ${infs.length}`]].map(([k, l]) => `<button class="${filter === k ? "active" : ""}" data-evf="${k}">${l}</button>`).join("")}</div>
      <span class="hint">Facts quote the company's own pages. Inferences are the agent's interpretation and cite the facts they rest on.</span></div>
      <div class="ev-grid">${list.map((e) => `<article class="ev-card ${e.kind}" id="ev-${e.id}">
        <header class="ev-src"><span class="tag ${e.kind}">${e.kind === "fact" ? "Fact" : "Inference"}</span><span class="ev-cat">${esc(CAT_LABEL[e.category] || e.category)}</span>
          ${e.source_url ? `<a class="ev-page" href="${esc(e.source_url)}" target="_blank" rel="noopener" title="${esc(e.source_url)}">${icon("external", "sm")}${esc(pagePath(e.source_url))}</a>` : ""}</header>
        <b class="ev-claim">${esc(e.claim)}</b>
        ${e.snippet ? `<blockquote>“${esc(e.snippet)}”</blockquote>` : ""}
        <footer class="ev-foot"><span class="ev-conf" title="Confidence ${pct(e.confidence)}"><i style="width:${Math.round((e.confidence || 0) * 100)}%"></i></span><span>${pct(e.confidence)} sure</span>
          ${e.origin === "demo" ? '<span class="tag demo">Demo page</span>' : ""}<span class="faint">${fmtDateTime(e.observed_at)}</span>
          ${e.basis?.length ? `<span>Based on ${e.basis.map((b) => `<button class="chip btnlike" data-ev="${b}">#${b}</button>`).join(" ")}</span>` : ""}</footer></article>`).join("") || `<div class="card">${empty({ title: "No evidence yet", text: working ? "Research is in progress." : "Research has not produced evidence for this company." })}</div>`}</div>`;
    $$("[data-evf]").forEach((b) => b.onclick = () => { history.replaceState(null, "", `#/company/${c.id}?tab=evidence&ev=${b.dataset.evf}`); pageCompany(main, { ...r, query: { tab: "evidence", ev: b.dataset.evf } }); });
  } else if (tab === "outreach") {
    const DS = { draft: ["accent", "Waiting for you"], approved: ["accent", "Approved"], sent: ["green", "Sent"], rejected: ["amber", "Rejected"] };
    tb.innerHTML = `<div class="grid-2"><div class="stack"><section class="cp-c"><header><h3>Conversation</h3><small>${plural(d.messages.length, "message")}</small></header>
        ${d.messages.length ? thread(d.messages) : '<p class="cp-say">Nothing sent yet. Every first email needs your approval before it goes out.</p>'}</section></div>
      <div class="stack"><section class="cp-c"><header><h3>Emails written</h3></header>${d.drafts.length ? `<ul class="cp-also">${d.drafts.map((x) => { const [tone, l] = DS[x.status] || ["", x.status]; return `<li><a href="#/approvals?draft=${x.id}">${pic({ initial: "mail", follow_up: "mailclock", reply: "reply" }[x.kind] || "mail")}<div><b>${esc(x.subject)}</b><small>${KIND_LABEL[x.kind]}, ${relTime(x.updated_at)}</small><span class="pill ${tone}">${esc(l)}</span></div></a></li>`; }).join("")}</ul>` : '<p class="cp-say">Nothing written yet.</p>'}</section>
      <section class="cp-c"><header><h3>Calls</h3><a class="btn k3" href="#/meetings">Calendar</a></header>${d.meetings.length ? `<ul class="cp-also">${d.meetings.map((m) => `<li>${pic("calendar")}<div><b>${fmtIST(m.start_utc)}</b><small>30 min, ${m.provider === "demo" ? "demo calendar" : "Google Calendar"}</small><span class="pill ${{ confirmed: "green", tentative: "amber" }[m.status] || ""}">${esc(MEETING_LABEL[m.status] || m.status)}</span></div></li>`).join("")}</ul>` : '<p class="cp-say">No call booked yet.</p>'}</section></div></div>`;
  } else {
    const TS = { succeeded: "Done", failed: "Failed", running: "Working", queued: "Waiting", cancelled: "Stopped" };
    tb.innerHTML = `<section class="cp-c"><header><h3>Agent history</h3><small>${plural(d.events.length, "step")}</small></header><div class="timeline">${d.events.map((e) => eventRow(e, { showCompany: false })).join("") || empty({ title: "No activity" })}</div></section>
      ${d.tasks.length ? `<details class="cp-c cp-tech"><summary><h3>Technical record</h3><small>${plural(d.tasks.length, "task")}</small>${icon("chevron", "sm")}</summary><div class="table-wrap"><table class="table"><thead><tr><th>Agent</th><th>Result</th><th>Status</th><th>Tries</th><th>When</th></tr></thead><tbody>
      ${d.tasks.map((t) => `<tr><td>${esc(agentLabel(t.agent))}</td><td>${t.error ? `<span class="error-text">${esc(t.error)}</span>` : esc(t.summary || "")}</td><td>${taskPill(t.status).replace(`>${t.status}<`, `>${TS[t.status] || t.status}<`)}</td><td>${t.attempts} of ${t.max_attempts}</td><td class="nowrap">${relTime(t.finished_at || t.started_at || t.created_at)}</td></tr>`).join("")}</tbody></table></div></details>` : ""}`;
  }

  $$("[data-ev]").forEach((b) => b.onclick = () => {
    const go = () => { const el = $(`#ev-${b.dataset.ev}`); if (el) { el.scrollIntoView({ behavior: "smooth", block: "center" }); el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash"); } };
    if (tab !== "evidence") { history.replaceState(null, "", `#/company/${c.id}?tab=evidence`); pageCompany(main, { ...r, query: { tab: "evidence" } }).then(go); } else go();
  });
  $$("[data-primary]").forEach((b) => b.onclick = () => withBusy(b, async () => { await api("POST", `/api/contacts/${b.dataset.primary}/primary`); toast("Primary contact updated"); pageCompany(main, r); }));
  const reload = () => pageCompany(main, r);
  $$("[data-act]").forEach((b) => b.onclick = () => companyAction(b, b.dataset.act, c, reload));
  state.live = working ? reload : null;
}

const fmtMs = (ms) => ms == null ? '<span class="faint">—</span>' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
function taskPill(s) { return `<span class="pill ${{ succeeded: "green", failed: "red", running: "blue live", queued: "", cancelled: "amber" }[s] || ""}">${esc(s)}</span>`; }

// Conversation view: older messages collapse to one line (click to expand) so the latest exchange is on screen.
function thread(messages) {
  return `<div class="thread">${messages.map((m, i) => msgCard(m, i < messages.length - 2)).join("")}</div>`;
}

function msgCard(m, collapsed = false) {
  const out = m.direction === "out";
  if (collapsed) {
    return `<details class="msg ${out ? "out" : "in"} collapsed"><summary class="msg-head"><span class="truncate">${out ? "<b>You</b>" : "<b>Prospect</b>"} · ${fmtDateTime(m.created_at)} · <span class="faint">${esc((m.body || "").replace(/\s+/g, " ").slice(0, 90))}</span></span>${out ? "" : classPill(m.classification)}</summary>
      <div class="msg-body">${esc(m.body)}</div></details>`;
  }
  return `<div class="msg ${out ? "out" : "in"}"><div class="msg-head"><span><b>${out ? "You wrote" : "They wrote"}</b> ${fmtDateTime(m.created_at)}</span>
    ${out ? (m.delivery === "simulated" ? '<span class="tag sim" title="Recorded in the simulated outbox. No email left this machine">Simulated send</span>' : '<span class="tag">Sent</span>') : (m.delivery === "inbound-simulated" ? '<span class="tag sim">Simulated reply</span>' : "")}</div>
    ${m.subject ? `<div class="msg-sub">${esc(m.subject)}</div>` : ""}<div class="msg-body">${esc(m.body)}</div>
    ${!out ? `<div class="msg-foot"><span>Read as <b>${esc((CLASS_LABEL[m.classification] || "being read now").toLowerCase())}</b>${m.confidence != null ? `, ${pct(m.confidence)} sure` : ""}${m.next_action ? `. Next: ${esc(m.next_action.charAt(0).toLowerCase() + m.next_action.slice(1))}` : ""}</span>${m.needs_human ? '<span class="pill amber">Needs you</span>' : ""}</div>` : ""}</div>`;
}

async function companyAction(btn, act, c, reload) {
  if (act === "find-contact") return withBusy(btn, async () => { await api("POST", `/api/companies/${c.id}/resume`, { stage: "contacts" }); toast("Looking up the decision-maker's email"); reload(); });
  if (act === "resume") return withBusy(btn, async () => { await api("POST", `/api/companies/${c.id}/resume`, {}); toast("Pipeline resumed"); reload(); });
  if (act === "qualify" || act === "disqualify") {
    const decision = act === "qualify" ? "qualified" : "disqualified";
    return modal({ title: act === "qualify" ? "Mark this company as a fit?" : "Mark this company as not a fit?", ic: "target", desc: "Your decision is recorded next to the agent's assessment.",
      body: `<div class="field"><label for="note">Why?</label><input id="note" class="input" maxlength="300" placeholder="${act === "qualify" ? "e.g. Known from a referral" : "e.g. They sell to consumers"}"><span class="hint">Kept in Learning, under what the agent got wrong.</span></div>`, confirm: act === "qualify" ? "Mark as a fit" : "Not a fit",
      onConfirm: async (ov) => { const note = $("#note", ov).value.trim(); if (note.length < 3) { $("#note", ov).focus(); throw new Error("Say why in a few words, so the agent's mistake is on record"); } await api("POST", `/api/companies/${c.id}/override`, { decision, note }); toast(act === "qualify" ? "Marked as a fit. The agent is finding a contact" : "Marked as not a fit"); reload(); } });
  }
  if (act === "move") return moveMenu(btn, c, reload);
  if (act === "add-contact") return addContactModal(c, reload);
  if (act === "follow-up") return withBusy(btn, async () => { const r = await api("POST", `/api/companies/${c.id}/follow-up`); toast("Follow-up written. Review it before it goes out"); location.hash = `#/approvals?draft=${r.draft_id}`; });
  if (act === "reply") return simulateReplyModal(c, reload);
  if (act === "crm") return withBusy(btn, async () => { await api("POST", `/api/companies/${c.id}/crm-sync`); toast("Saving the company record"); setTimeout(reload, 1200); });
  if (act === "more") {
    // the same rules as the Move menu, and only what works now: a greyed-out row helps nobody
    const pre = !["sent", "replied", "meeting_pending", "meeting_booked", "nurture", "follow_up_due", "opted_out", "closed_lost"].includes(c.status) && !WORKING.has(c.status);
    const waits = ["awaiting_approval", "approved"].includes(c.status), rerun = (stage, label, sub, ic) => ({ label, sub, icon: ic, onClick: async () => { try { await api("POST", `/api/companies/${c.id}/resume`, { stage }); toast(`${label}: the agent has started`); reload(); } catch (e) { toast(e.message, "error"); } } });
    return openMenu(btn, [...(pre ? [...(c.moves?.researching?.mode === "ask" ? [{ label: "Research again", sub: "Reads their website again", icon: "globe", onClick: () => moveCompany(c, "researching", reload) }] : []),
      rerun("qualify", "Check the fit again", "Scores what was already found", "target"), ...(c.icp_decision === "qualified" ? [rerun("contacts", "Find the contact again", "Then writes a new email", "person"), rerun("personalize", "Write a new email", "Uses the same contact", "pen")] : [])] : []),
      { label: "Save to the CRM again", sub: "Updates the company record", icon: "db", onClick: () => companyAction(btn, "crm", c, reload) },
      ...(c.is_demo && !pre ? [{ label: "Start this practice again", sub: "Back to its first email", icon: "refresh", onClick: () => restartPractice(c, reload) }] : []), ...(pre && waits ? [{ hint: "Starting any of the first four takes back the email that is waiting. A new one is written." }] : [])]);
  }
}

function addContactModal(c, reload) {
  return modal({ title: "Add a contact", ic: "person", desc: `Added manually for ${esc(c.name)}. The email is marked unverified.`,
    body: `<div class="field"><label for="cn">Full name</label><input id="cn" class="input" autocomplete="off"></div>
      <div class="field"><label for="ct">Title</label><input id="ct" class="input" placeholder="e.g. Head of Security"></div>
      <div class="field"><label for="ce">Work email</label><input id="ce" class="input" type="email"></div>
      <div class="field"><label for="cp">Profile URL (optional)</label><input id="cp" class="input" type="url"></div>`, confirm: "Add contact",
    onConfirm: async (ov) => { await api("POST", `/api/companies/${c.id}/contacts`, { name: $("#cn", ov).value, title: $("#ct", ov).value, email: $("#ce", ov).value, profile_url: $("#cp", ov).value || null }); toast("Contact added"); reload(); } });
}

async function simulateReplyModal(c, reload) {
  const templates = await api("GET", "/api/demo/reply-templates");
  return modal({ title: "Simulate an incoming reply", ic: "reply", wide: true,
    desc: "No inbox is connected, so replies are entered here. They are labelled <span class='tag sim'>Simulated reply</span> and go through the real Reply Intelligence agent.",
    body: `<div class="dlg-pick">${templates.map((t) => `<button type="button" class="key" data-t="${t.id}">${esc(t.label)}</button>`).join("")}</div>
      <div class="field"><label for="rb">Reply text</label><textarea id="rb" class="textarea" rows="6" placeholder="Paste or write the prospect's reply"></textarea></div>`,
    confirm: "Process reply",
    onOpen: (ov) => $$("[data-t]", ov).forEach((b) => b.onclick = () => { $$("[data-t]", ov).forEach((x) => x.classList.remove("on")); b.classList.add("on"); $("#rb", ov).value = templates.find((t) => t.id === b.dataset.t).body; }),
    onConfirm: async (ov) => { await api("POST", `/api/companies/${c.id}/replies`, { body: $("#rb", ov).value }); toast("Reply received. The agent is reading it now"); setTimeout(reload, 300); } });
}

// ------------------------------------------------------------------ Approvals
// Why a draft deserves a closer look before approving. Approving everything the same way turns review into reflex
// clicking, so the queue puts drafts with a reason first ("Needs your eyes") and the rest under "Ready to approve".
function draftChecks(x) {
  const out = [], st = (x.contact?.email_status || "").replace("demo-", "");
  if (!x.contact?.email) out.push("No recipient");
  else if (st === "invalid") out.push("Email invalid");
  else if (st && st !== "verified" && st !== "accept_all") out.push("Email not verified");
  if (x.kind === "initial" && !(x.evidence || []).length) out.push("No sources");
  if (x.confidence != null && x.confidence < 0.7) out.push("Low confidence");
  const stop = firstStop(x.checks); if (stop && stop.kind !== "address" && CHECK_SHORT[stop.kind]) out.unshift(CHECK_SHORT[stop.kind]);
  if (x.meeting_id) out.push("Confirms a meeting");
  return out;
}

// Sending folds the letter up and into its envelope in the tray, and the envelope leaves: you see where it went.
async function mailAway() {
  const L = $("#editor > .card"), E = $("#queue .selected"); if (!L) return;
  const l = L.getBoundingClientRect(), e = E?.getBoundingClientRect();
  L.style.setProperty("--dx", `${e ? Math.round(e.left + e.width / 2 - l.left - l.width / 2) : 0}px`); L.style.setProperty("--dy", `${e ? Math.round(Math.max(-600, e.top + e.height / 2 - l.top)) : -120}px`);
  await Promise.all([motionOut(L, "letter-away", 460), motionOut(E, "env-away", 460)]);
}
async function pageApprovals(main, r) {
  // drafts in the send window are on their way out: they leave the queue (Undo brings them back)
  const every = await api("GET", "/api/drafts?status=draft,approved,unconfirmed"), unsure = every.filter((x) => x.status === "unconfirmed");
  const drafts = every.filter((x) => x.status !== "unconfirmed" && !outbox.has(`d${x.id}`)), settled = async () => { draftCache.clear(); await refreshMeta(); await pageApprovals(main, r); };
  if (!drafts.length) {
    const rv = state.review || {}, did = [[rv.send, "sent"], [rv.approve, "approved to send later"], [rv.discard, "rejected"]].filter(([n]) => n).map(([n, w]) => `${n} ${w}`);
    main.innerHTML = page(head("Approvals", "Every email the agent writes waits here for you. Nothing is sent without your approval."),
      unsureCards(unsure) + (rv.done ? `<div class="card queue-done"><div class="qd-mark" aria-hidden="true"><svg viewBox="0 0 52 52"><circle cx="26" cy="26" r="23"/><path d="m16 27 7 7 14-15"/></svg></div>
          <h2>Queue cleared</h2><p class="muted">You reviewed ${plural(rv.done, "email")} in this sitting${did.length ? `: ${did.join(", ")}` : ""}. Nothing else is waiting on you here.</p>
          <p class="small faint">Replies land in the inbox, and the agent drafts the answer for you to approve. New drafts appear here as soon as they are written.</p>
          <div class="actions"><a class="btn primary" href="#/inbox">Open inbox</a><a class="btn" href="#/meetings">See meetings</a><a class="btn" href="#/overview">Back to overview</a></div></div>`
      : `<div class="card">${empty({ ic: "check", title: "You're all caught up", text: "Every draft has been reviewed. Replies from prospects land in the inbox; new drafts appear here as the agent writes them.",
        actions: '<a class="btn primary" href="#/inbox">Open inbox</a><a class="btn" href="#/meetings">See meetings</a><a class="btn" href="#/discovery">Import more companies</a>' })}</div>`));
    wireUnsure(main, settled);
    state.live = async () => { if (state.meta?.awaiting_approval) await pageApprovals(main, r); };
    return;
  }
  // Tabs on the work card filter the queue by kind of email; the selected draft opens beside it.
  const kind = r.query.kind || "";
  const KINDS = [["", "All"], ["reply", "Replies"], ["initial", "First emails"], ["follow_up", "Follow-ups"]];
  const shown = drafts.filter((x) => !kind || x.kind === kind);
  const pool = shown.length ? shown : drafts;
  const eyes = pool.filter((x) => draftChecks(x).length), ready = pool.filter((x) => !draftChecks(x).length);
  const list = [...eyes, ...ready];
  const selectedId = +(r.query.draft || 0) && list.some((x) => x.id === +r.query.draft) ? +r.query.draft : list[0].id;
  // Switching drafts: keep the current email (and the queue's scroll) on screen until the next one has loaded,
  // so moving through the queue never flashes a loading skeleton.
  const oldEditor = $("#editor", main), prevScroll = $("#queue", main)?.scrollLeft || 0;
  const prevEditor = !oldEditor ? "" : $(".letter-away, .discard", oldEditor) ? " " : oldEditor.innerHTML; // a sent/rejected email stays gone
  main.innerHTML = page(head("Approvals", `${plural(drafts.length, "email")} waiting. Nothing is sent without your approval; your edits teach the agent.`,
      `<span class="kbd-hint" title="J / K move through the queue · Ctrl+Enter approves and sends"><kbd>J</kbd><kbd>K</kbd><kbd>Ctrl</kbd><kbd>Enter</kbd></span>`),
    `${unsureCards(unsure)}<section class="card work ap"><div class="work-tabs" role="tablist">${KINDS.map(([k, l]) => { const n = drafts.filter((x) => !k || x.kind === k).length;
        return n || !k ? `<a role="tab" class="${kind === k ? "active" : ""}" href="#/approvals${k ? `?kind=${k}` : ""}">${l} <span class="n">${n}</span></a>` : ""; }).join("")}</div>
      <div class="ap-h"><h3>${plural(list.length, "email")} to review</h3><div class="ap-n"><button type="button" class="key" id="ap-prev" aria-label="Previous email">${icon("chevron")}</button><span id="ap-at"></span><button type="button" class="key" id="ap-next" aria-label="Next email">${icon("chevron")}</button><button type="button" class="key ap-all" id="ap-all" aria-pressed="false">See all</button></div></div>
      ${(() => { const done = state.review?.done || 0, segs = [[done, "reviewed", "#23a86f"], [eyes.length, "check first", "#e59a2c"], [ready.length, "ready to send", "#3f7df0"]].filter(([n]) => n);
        return `<div class="ap-p"><div class="ap-t" aria-hidden="true">${segs.map(([n, , c]) => `<i style="flex:${n};--q:${c}"></i>`).join("")}</div><div class="run-l">${segs.map(([n, l, c]) => `<span style="--q:${c}"><b>${n}</b> ${l}</span>`).join("")}</div></div>`; })()}
      <div class="tray" id="queue" role="listbox" aria-label="Emails waiting for approval" aria-orientation="horizontal">
      ${list.map((x) => { const why = draftChecks(x), warn = why.length; return `<a class="env ${warn ? "e-check" : "e-ready"}${x.id === selectedId ? " selected" : ""}" href="#/approvals?draft=${x.id}${kind ? `&kind=${kind}` : ""}" data-q="${x.id}" role="option" aria-selected="${x.id === selectedId}">
        <i class="env-p" aria-hidden="true"></i><span class="env-x"><span class="env-h">${face({ name: x.company.name }, "avatar")}<b>${esc(x.company.name)}</b></span><span class="env-t">${esc(x.subject)}</span>
        <span class="env-s">${esc(x.status === "approved" ? "Approved, not sent" : why[0] || "Ready")}${why.length > 1 ? ` +${why.length - 1}` : ""}${x.company.is_demo ? "<em>Demo</em>" : ""}</span></span></a>`; }).join("")}
      </div>
      <div class="desk"><div id="editor">${prevEditor || skeleton(8)}</div><div id="why"></div></div></section>`);
  // the tray keeps its place, and always shows the envelope whose letter is open
  wireUnsure(main, settled);
  const tray = $("#queue", main), openEnv = $(".selected", tray), at = list.findIndex((x) => x.id === selectedId);
  const seat = () => { if (!openEnv || tray.classList.contains("all")) return; const x = openEnv.offsetLeft - tray.offsetLeft; if (x < tray.scrollLeft + 20 || x + openEnv.offsetWidth > tray.scrollLeft + tray.clientWidth - 20) tray.scrollLeft = x - (tray.clientWidth - openEnv.offsetWidth) / 2; };
  tray.scrollLeft = prevScroll; seat();
  $("#ap-at").textContent = `${at + 1} of ${list.length}`;
  [["#ap-prev", -1], ["#ap-next", 1]].forEach(([s, d]) => { const to = $$("[data-q]", tray)[at + d], b = $(s); b.disabled = !to; b.onclick = () => to?.click(); });
  $("#ap-all").onclick = (e) => { const on = tray.classList.toggle("all"); e.currentTarget.textContent = on ? "Show one row" : "See all"; e.currentTarget.setAttribute("aria-pressed", on); seat(); };
  if (main.getBoundingClientRect().top < -80) scrollTo({ top: 0 }); // after a send, start the next one from the top
  await renderEditor(selectedId, main, r);
}

// Approvals: tie each piece of evidence to the sentence in the email that relies on it. Point at (or tab to) a piece
// of evidence and that sentence lights up behind the text; each item also says where it is used, or that it isn't.
const STOP = new Set("the and for with that this from your you are was were have has had its our their they them about into over just also than then what when where which while will would could should been being very more most such only into onto".split(" "));
const tokensOf = (s) => new Set((s.toLowerCase().match(/[a-z0-9]+/g) || []).filter((w) => (w.length > 2 || /\d/.test(w)) && !STOP.has(w)));
function sentenceSpans(text) {
  const out = []; const re = /[^.!?\n]+[.!?]*/g; let m;
  while ((m = re.exec(text))) { const s = m[0]; const lead = s.length - s.trimStart().length; if (s.trim().length > 3) out.push({ start: m.index + lead, end: m.index + s.trimEnd().length, text: s.trim() }); }
  return out;
}
// A sentence that states something specific about the prospect (a number, funding, hiring, an audit, a launch) should
// rest on a source. Time asks like "15 minutes" are not claims.
const CLAIMY = /\$|%|\b\d{2,}\b|\b(raised|raise|funding|series [a-e]|seed|hiring|hired|launch(ed|es)?|announced|acquired|soc ?2|iso ?27001|hipaa|gdpr|pci|audit|customers|expan(d|ding|sion)|grew|growth|revenue|valuation)\b/i;
const NOT_CLAIM = /\b\d+\s*(-|–)?\s*(min|mins|minute|minutes|hour|hours)\b|\bSprinto\b/i;
// only sentences about the prospect count: they name the company, speak to "you", or report something seen
const ABOUT_THEM = (name) => new RegExp(`\\b(you|your|you're|you've|saw|noticed|read|congrat\\w*)\\b${name ? `|${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}` : ""}`, "i");
function linkEvidence(textarea, evidence, company = "") {
  const wrap = textarea.closest(".hl-wrap"), back = wrap && $(".hl-back", wrap);
  const items = $$("#why .ev-item"), claims = $("#claims");
  if (!back) return { refresh() {} };
  evidence = evidence || [];
  // the backdrop must lay text out exactly like the textarea
  const cs = getComputedStyle(textarea);
  for (const p of ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft", "borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth", "tabSize"]) back.style[p] = cs[p];
  let lit = null; // { start, end, warn }
  const match = (ev) => {
    const want = tokensOf(`${ev.claim} ${ev.snippet || ""}`);
    let best = null;
    for (const s of sentenceSpans(textarea.value)) {
      let hit = 0; for (const w of tokensOf(s.text)) if (want.has(w)) hit++;
      if (hit >= 2 && (!best || hit > best.hit)) best = { ...s, hit };
    }
    return best;
  };
  const unsupported = () => {
    const backed = new Set(evidence.map((ev) => match(ev)?.start).filter((x) => x != null));
    const spans = sentenceSpans(textarea.value);
    const about = ABOUT_THEM(company);
    return spans.filter((s, i) => i > 0 && i < spans.length - 1 && CLAIMY.test(s.text) && about.test(s.text) && !NOT_CLAIM.test(s.text) && !backed.has(s.start));
  };
  const paint = () => {
    const t = textarea.value, span = lit;
    back.innerHTML = span ? `${esc(t.slice(0, span.start))}<mark class="${span.warn ? "warn" : ""}">${esc(t.slice(span.start, span.end))}</mark>${esc(t.slice(span.end))}\n` : `${esc(t)}\n`;
  };
  const label = () => items.forEach((el) => {
    const s = match(evidence[+el.dataset.ev]);
    $(".ev-use", el).innerHTML = s ? `<small>The email says</small><span>“${esc(s.text)}”</span>` : "<small>Not used in this email</small>";
    el.classList.toggle("unused", !s);
  });
  const check = () => {
    if (!claims) return;
    const bad = unsupported(), used = evidence.filter((ev) => match(ev)).length;
    claims.innerHTML = `<div class="claim-sum light ${bad.length ? "l-warn" : "l-ok"}"><i>${icon(bad.length ? "alert" : "check", "sm")}</i><span>${bad.length
      ? `${plural(bad.length, "sentence")} with no source` : evidence.length ? "Every fact has a source" : "No facts to check"}</span></div>
      ${bad.map((b) => `<button type="button" class="claim-row" data-s="${b.start}" data-e="${b.end}">“${esc(b.text)}”</button>`).join("")}`;
    $$(".claim-row", claims).forEach((el) => {
      const on = () => { lit = { start: +el.dataset.s, end: +el.dataset.e, warn: true }; paint(); };
      const off = () => { lit = null; paint(); };
      el.onmouseenter = on; el.onfocus = on; el.onmouseleave = off; el.onblur = off;
      el.onclick = () => { textarea.focus(); textarea.setSelectionRange(+el.dataset.s, +el.dataset.e); };
    });
  };
  const on = (el) => { const sp = match(evidence[+el.dataset.ev]); lit = sp ? { start: sp.start, end: sp.end } : null; items.forEach((x) => x.classList.toggle("lit", x === el)); paint(); };
  const off = () => { lit = null; items.forEach((x) => x.classList.remove("lit")); paint(); };
  items.forEach((el) => { el.onmouseenter = () => on(el); el.onfocus = () => on(el); el.onmouseleave = off; el.onblur = off; });
  label(); paint(); check();
  let t; return { refresh() { label(); paint(); clearTimeout(t); t = setTimeout(check, 250); } };
}

// Moving through the queue should feel instant: while you read one draft, the next two are fetched in the background.
// A prefetched copy is used once, only if it is under 20 seconds old, and the cache is cleared whenever anything changes.
const draftCache = new Map();
function prefetchDrafts(ids) {
  for (const id of ids) if (id && !draftCache.get(id)) {
    draftCache.set(id, api("GET", `/api/drafts/${id}`).then((d) => ({ d, t: Date.now() })).catch(() => null));
  }
}
async function loadDraft(id) {
  const hit = draftCache.get(id);
  draftCache.set(id, undefined);
  const got = hit && await hit;
  return withFreshTimes(got && Date.now() - got.t < 20000 ? got.d : await api("GET", `/api/drafts/${id}`));
}

async function renderEditor(id, main, r) {
  const d = await loadDraft(id);
  { const ids = $$("#queue [data-q]").map((a) => +a.dataset.q), at = ids.indexOf(+id); prefetchDrafts([ids[at + 1], ids[at + 2]].filter((x) => x && !draftCache.get(x))); }
  const ct = d.contact || {};
  const isApproved = d.status === "approved";
  const regenerating = { v: false }, changed0 = d.body.trim() !== (d.original_body || d.body).trim() || d.subject.trim() !== (d.original_subject || d.subject).trim();
  const okAddr = /verified|accept_all/.test((ct.email_status || "").replace("unverified", "")), fresh = state.openLetter !== d.id; state.openLetter = d.id;
  $("#editor").innerHTML = `<div class="card email-card letter${fresh ? " rise" : ""}">
    <div class="lt-h">${face({ name: ct.name || d.company.name }, "avatar")}<div class="lt-w">${ct.name ? `<b>${esc(ct.name)}</b><span>${ct.title ? `${esc(ct.title)}, ` : ""}<a class="link" href="#/company/${d.company.id}">${esc(d.company.name)}</a> ${demoTag(d.company)}</span><span class="lt-m">${esc(ct.email || "")}</span>`
        : `<b>No recipient yet</b><span>Add a contact for <a class="link" href="#/company/${d.company.id}">${esc(d.company.name)}</a> first</span>`}</div>
      ${pic(d.kind === "reply" ? "reply" : "mail", "", { size: "big" })}<span class="lt-k">${KIND_LABEL[d.kind]}</span></div>
    ${d.inbound ? `<div class="lt-in"><small>They wrote ${classPill(d.inbound.classification)}</small><p class="pre">${esc(d.inbound.body)}</p></div>` : ""}
    ${checkList(d.checks)}
    <div class="lt-s"><label for="subj">Subject</label><input id="subj" class="input email-subject" value="${esc(d.subject)}"></div>
    <div class="hl-wrap"><div class="hl-back" aria-hidden="true"></div><textarea id="body" class="textarea email-body" aria-label="Email body" spellcheck="true">${esc(d.body)}</textarea></div>
    <div class="field lt-why" id="why-ch"${changed0 ? "" : " hidden"}><label for="why-c">Why did you change it? (optional)</label><input id="why-c" class="input" maxlength="300" value="${esc(d.edit_reason || "")}" placeholder="e.g. Too formal for a small team"><span class="hint">The agent reads this before it writes a similar email.</span></div>
    ${d.preferences_applied?.length ? `<div class="lt-pref"><span>Written your way:</span>${d.preferences_applied.map((p) => `<span class="chip on">${esc(p)}</span>`).join("")}</div>` : ""}
    <div class="lights"><div class="light ${okAddr ? "l-ok" : ct.email ? "l-warn" : "l-bad"}"><i>${icon(okAddr ? "check" : "alert", "sm")}</i><span>${okAddr ? "Address confirmed" : ct.email ? "Address not confirmed" : "No address"}</span></div>
      <div class="claims" id="claims" aria-live="polite"></div><div class="light l-info"><i>${icon("file", "sm")}</i><span id="wc"></span></div></div>
    <div class="email-foot lt-f">${isApproved ? `<button class="btn primary big3d" id="send">${icon("send")}<span>Send now</span></button>` : `<button class="btn primary big3d" id="approve-send" title="Ctrl+Enter">${icon("send")}<span>Approve & send</span></button>`}
      <div class="lt-b"><button class="btn k3" id="save" disabled>Save changes</button>${isApproved ? "" : '<button class="btn k3" id="approve">Approve, send later</button>'}
        ${d.kind === "initial" ? `<button class="btn k3" id="regen">${icon("edit", "sm")}Write it again</button>` : ""}<button class="btn k3 danger" id="reject">${icon("x", "sm")}Reject</button></div></div></div>
    <p class="fp-note ap-note">${icon("clock", "sm")}<span>${!state.meta?.sends_mail || (d.company.is_demo && !state.meta.sends_to) ? "Practice only: this email is recorded here and never sent." : `It leaves as soon as you click Approve and send${state.meta.sends_to ? `, to ${esc(state.meta.sends_to)}` : ""}.`}${isApproved ? ` You approved this ${relTime(d.approved_at)}; editing it again needs a new approval.` : ""}</span></p>`;

  const qual = d.qualification, host = (u) => { try { return pagePath(u).replace(/^www\./, ""); } catch { return u; } };
  $("#why").innerHTML = `<div class="why3">
      ${d.meeting ? `<div class="notice ${d.meeting.status === "tentative" ? "warn" : "ok"}">${icon("calendar")}<div>${fmtIST(d.meeting.start_utc)} is held as <b>${esc(d.meeting.status)}</b>${d.meeting.simulated ? " on the demo calendar" : ""}. Sending this confirms it.</div></div>` : ""}
      ${d.evidence.length ? `<section><h3>Where each fact comes from</h3><div class="facts3">${d.evidence.map((e, i) => `<div class="ev-item fact3" tabindex="0" data-ev="${i}"><p class="ev-use"></p>
          <div class="win"><div class="win-b"><i></i><i></i><i></i>${e.source_url ? `<a href="${esc(e.source_url)}" target="_blank" rel="noopener">${esc(host(e.source_url))}${icon("external", "sm")}</a>` : "<span>No link</span>"}</div>
            <div class="win-x">${e.snippet ? `<blockquote>“${esc(e.snippet)}”</blockquote>` : ""}<small>${esc(e.claim)}${e.kind === "fact" ? "" : ". This is the agent's reading, not stated on the page"}${e.origin === "demo" ? " (demo page)" : ""}</small></div></div></div>`).join("")}</div></section>` : ""}
      ${qual ? (() => { const th = +((qual.rationale || "").match(/(\d+) threshold/) || [])[1] || +state.meta?.icp_threshold || 65, ok = qual.score >= th; return `<section class="fit3">${ring(qual.score, th, qual.decision)}<div><h3>${ok ? "A good fit" : "Below your pass mark"}</h3><p>You asked for at least ${th}.</p>
        <a class="link" href="#/company/${d.company.id}">See all ${qual.criteria.length} rules</a></div></section>`; })() : ""}
      <details class="how3"><summary><span>How it was written</span>${icon("chevron", "sm")}</summary><div><p>${esc(d.rationale || "No notes for this one.")}</p>
        <p>${d.engine === "rules" ? "Written by the built-in rules" : d.engine ? "Written by Groq" : "Written by the agent"}${d.confidence != null ? `, ${pct(d.confidence)} sure` : ""}.</p>
        <ul>${d.versions.slice().reverse().map((v) => `<li><b>Version ${v.version}, ${v.author === "human" ? "you" : "the agent"}</b><span>${v.note ? `${esc(v.note)}, ` : ""}${relTime(v.created_at)}</span></li>`).join("")}</ul></div></details></div>`;

  const subj = $("#subj"), body = $("#body"), save = $("#save");
  const wc = () => {
    $("#wc").textContent = `${(body.value.match(/\b[\w'’-]+\b/g) || []).length} words`;
    body.style.height = "auto"; body.style.height = `${Math.max(240, body.scrollHeight + 4)}px`;
  };
  wc();
  const evidenceLink = linkEvidence(body, d.evidence, d.company.name);
  const markDirty = () => { state.dirty = subj.value !== d.subject || body.value !== d.body; save.disabled = !state.dirty; $("#why-ch").hidden = !(state.dirty || changed0); wc(); evidenceLink.refresh(); };
  subj.oninput = markDirty; body.oninput = markDirty;
  // Sending answers the click with a brief exit (the email lifts away, its queue row folds shut) and the next draft
  // appears at once. Rejecting drops the card instead. Kept short: this runs once per draft, dozens of times.
  const after = async (msg, how = "send", action = null) => {
    state.dirty = false; draftCache.clear();
    state.review = state.review || { done: 0 }; state.review.done += 1; // progress shown in the queue header
    state.review[how] = (state.review[how] || 0) + 1;  // send / approve / discard, for the end-of-queue summary
    await Promise.all([motionOut($("#editor > .card"), "discard"), motionOut($("#queue .selected"), "env-away", 460)]);
    toast(msg, "ok", action);
    const kind = r.query.kind; history.replaceState(null, "", `#/approvals${kind ? `?kind=${kind}` : ""}`);
    await pageApprovals(main, { ...r, query: kind ? { kind } : {} });
  };
  const who = ct.name || d.company.name;
  const sentMsg = (res) => `${d.kind === "reply" ? "Reply" : "Email"} sent to ${who}${res.delivery === "simulated" ? " (simulated: demo outbox)" : ""}. ${d.meeting ? "The meeting is confirmed." : "If they don't reply, a follow-up draft will appear here."}`;
  const convo = { label: "View conversation", href: `#/inbox?c=${d.company.id}` };

  save.onclick = () => withBusy(save, async () => { const said = why(); await api("PUT", `/api/drafts/${id}`, { subject: subj.value, body: body.value }); if (said.reason) await api("POST", `/api/drafts/${id}/edit-reason`, said); state.dirty = false; draftCache.clear(); toast("Draft saved"); await renderEditor(id, main, r); });
  // Sending can't be undone (the email has left), so the button confirms it plainly instead of offering Undo.
  // Approve & send: the email leaves at once and the next draft opens straight away
  const queueSend = async (btn, run) => {
    const key = `d${id}`, payload = { subject: subj.value, body: body.value, ...why() };
    const shown = doneMorph(btn, "Sending");
    scheduleSend({ key, who, run: () => run(payload),
      onSent: (res) => d.meeting && d.meeting.status !== "cancelled"
        ? celebrateBooking({ company: d.company.name, start: d.meeting.start_utc, meetingId: d.meeting.id, simulated: d.meeting.simulated, note: "Reply sent · intro call confirmed" })
        : toast(sentMsg(res), "ok", convo),
      onUndo: () => { if (state.review?.done) { state.review.done -= 1; state.review.send = Math.max(0, (state.review.send || 0) - 1); }
        draftCache.clear(); if (location.hash.startsWith("#/approvals")) { const want = `#/approvals?draft=${id}`; if (location.hash === want) route(); else location.hash = want; } } });
    state.dirty = false; draftCache.clear();
    state.review = state.review || { done: 0 }; state.review.done += 1; state.review.send = (state.review.send || 0) + 1;
    await shown; await mailAway();
    const kind = r.query.kind; history.replaceState(null, "", `#/approvals${kind ? `?kind=${kind}` : ""}`);
    await pageApprovals(main, { ...r, query: kind ? { kind } : {} });
  };
  const redraw = async () => { draftCache.clear(); await renderEditor(id, main, r); };
  const why = () => { const v = $("#why-c")?.value.trim(); return v && !$("#why-ch").hidden ? { reason: v } : {}; };
  const saveEdits = async () => { if (state.dirty) { await api("PUT", `/api/drafts/${id}`, { subject: subj.value, body: body.value }); state.dirty = false; draftCache.clear(); } };
  $$("#editor [data-fix]").forEach((b) => b.onclick = () => withBusy(b, () => runFix(d, d.checks[+b.dataset.fix], { before: saveEdits, after: redraw })));
  // the server refuses an email that fails a check, so say it at once
  const clear = async () => {
    if (state.dirty) { await saveEdits(); d.checks = (await api("GET", `/api/drafts/${id}`)).checks; if (firstStop(d.checks)) await redraw(); }
    const stop = firstStop(d.checks); if (!stop) return true;
    if (await handleStop(d, stop, redraw)) return false;
    toast(`${stop.title}. Fix it, then send.`, "error"); const box = $("#editor .checks"); box?.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" }); $("[data-fix]", box || document)?.focus({ preventScroll: true });
    return false;
  };
  const approve = (send, btn) => async () => {
    if (!(await clear())) return;
    if (send) return queueSend(btn, (p) => api("POST", `/api/drafts/${id}/approve`, { ...p, send: true }));
    await api("POST", `/api/drafts/${id}/approve`, { subject: subj.value, body: body.value, ...why(), send: false });
    await doneMorph(btn, "Approved");
    await after(`Approved. It stays in the queue until you send it.`, "approve", null);
  };
  $("#approve") && ($("#approve").onclick = (e) => withBusy(e.currentTarget, approve(false, e.currentTarget)));
  $("#approve-send") && ($("#approve-send").onclick = (e) => withBusy(e.currentTarget, approve(true, e.currentTarget)));
  $("#send") && ($("#send").onclick = (e) => { const btn = e.currentTarget; withBusy(btn, async () => {
    if (state.dirty) throw new Error("You edited this approved email. Approve the new version first, then send it.");
    if (!(await clear())) return;
    await queueSend(btn, () => api("POST", `/api/drafts/${id}/send`));
  }); });
  $("#reject").onclick = () => modal({ title: "Reject this draft?", desc: "It stays on record. You can regenerate a new version afterwards.", danger: true, confirm: "Reject",
    body: `<div class="field"><label for="why-r">Reason (optional)</label><input id="why-r" class="input" placeholder="e.g. Wrong angle for this company"></div>`,
    onConfirm: async (ov) => { await api("POST", `/api/drafts/${id}/reject`, { reason: $("#why-r", ov).value }); ov.remove();
      await after(`Draft for ${d.company.name} rejected.`, "discard", [
        { label: "Undo", undo: async () => { await api("POST", `/api/drafts/${id}/restore`); if (state.review?.done) { state.review.done -= 1; state.review.discard = Math.max(0, (state.review.discard || 0) - 1); } draftCache.clear(); toast(`Draft for ${d.company.name} is back in your queue`); const want = `#/approvals?draft=${id}`; if (location.hash === want) route(); else location.hash = want; } },
        { label: "Open company", href: `#/company/${d.company.id}` }]); } });
  $("#regen")?.addEventListener("click", (e) => openMenu(e.currentTarget, [
    { hint: "Rewrite with an instruction (your learned preferences still apply)" },
    ...[["shorter", "Make it shorter", "shorter"], ["stronger", "Stronger personalization", "radar"], ["warmer", "Warmer tone", "warm"], ["formal", "More formal", "formal"], [null, "Just write it again", "refresh"]]
      .map(([k, l, ic]) => ({ label: l, icon: ic, onClick: () => regenerate(k) }))]));
  async function regenerate(instruction) {
    if (state.dirty && !(await ask("Replace your edits?", "A new version is written, and the edits you have not saved are lost.", "Write a new version"))) return;
    state.dirty = false; regenerating.v = true;
    $("#editor .card").style.opacity = ".55";
    try {
      await api("POST", `/api/drafts/${id}/regenerate`, { instruction });
      for (let i = 0; i < 60; i++) {
        await new Promise((res) => setTimeout(res, 700));
        const nd = await api("GET", `/api/drafts/${id}`);
        if (nd.versions.length > d.versions.length || nd.status !== d.status) { toast("New version ready"); return renderEditor(id, main, r); }
      }
      toast("Still working. Check back in a moment", "error");
    } catch (e) { toast(e.message, "error"); $("#editor .card").style.opacity = "1"; }
  }
  if (r.query.rewrite && $("#regen")) { r.query.rewrite = ""; history.replaceState(null, "", `#/approvals?draft=${id}`); setTimeout(() => $("#regen")?.click(), 60); }
  body.onkeydown = subj.onkeydown = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); ($("#approve-send") || $("#send"))?.click(); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (!save.disabled) save.click(); }
  };
  state.live = null;
}

// ------------------------------------------------------------------ Inbox
// Inbox tabs follow what the prospect meant, so the replies worth acting on come first.
const INBOX_TABS = [
  ["needs", "Needs you", (it) => it.pending_drafts.length || (it.last_inbound?.needs_human && it.company.status === "replied") || it.company.status === "follow_up_due"],
  ["interested", "Interested", (it) => ["interested", "meeting_requested", "meeting_proposed", "reschedule_requested"].includes(it.last_inbound?.classification)],
  ["questions", "Questions & objections", (it) => ["objection", "product_question", "unclear"].includes(it.last_inbound?.classification)],
  ["notnow", "Not now", (it) => ["not_interested", "out_of_office", "unsubscribe"].includes(it.last_inbound?.classification)],
  ["awaiting", "Awaiting reply", (it) => !it.last_inbound],
  ["all", "All", () => true],
];
const OLD_INBOX_TAB = { needs_action: "needs", replied: "interested" };
// times the agent offered in a reply draft are its bullet lines ("• Tue 23 Dec, 11:00 AM IST")
const offeredTimes = (body) => (body || "").split("\n").map((l) => l.trim()).filter((l) => l.startsWith("•")).map((l) => l.replace(/^•\s*/, ""));

// An offered time ("Wed 23 Dec, 10:00 IST") as a small calendar page
const timePage = (t, on = false) => { const m = t.match(/(\w{3})\w*,? (\d{1,2}) (\w{3})\w*,? (\d{1,2}:\d{2})/); return m ? `<span class="tp${on ? " on" : ""}" role="img" aria-label="${esc(t)}"><span class="calp"><i>${m[3]}</i><b>${m[2]}</b><small>${m[1]}</small></span><b>${m[4]}</b></span>` : `<span class="chip on">${icon("calendar", "sm")}${esc(t)}</span>`; };

async function pageInbox(main, r) {
  const all = await api("GET", "/api/inbox?filter=all");
  const counts = Object.fromEntries(INBOX_TABS.map(([k, , f]) => [k, all.filter(f).length]));
  let filter = OLD_INBOX_TAB[r.query.f] || r.query.f || (counts.needs ? "needs" : "all");
  if (!INBOX_TABS.some(([k]) => k === filter)) filter = "all";
  const items = all.filter(INBOX_TABS.find(([k]) => k === filter)[2]);
  const sel = items.find((x) => x.company.id === +r.query.c) || items[0];
  const TRAY_IC = { needs: "mailalert", interested: "available", questions: "question", notnow: "clock", awaiting: "mailclock", all: "people" };
const TRAY = { needs: "#e59a2c", interested: "#23a86f", questions: "#8468e0", notnow: "#7c90b5", awaiting: "#3f7df0", all: "#5b86c9" };
  const stand = (it) => it.pending_drafts.length ? ["Answer ready for you", "#e59a2c"] : it.company.opted_out ? ["Opted out", "#7c90b5"] : it.company.status === "meeting_booked" ? ["Meeting booked", "#23a86f"]
    : it.last_inbound ? [CLASS_LABEL[it.last_inbound.classification] || "Being read", "#8468e0"] : ["Waiting for their reply", "#3f7df0"];
  main.innerHTML = page(head("Inbox", "Everyone you emailed, and what they said. The agent writes each answer; you decide what goes out."),
    `<div class="trays" role="tablist" aria-label="Conversations">${INBOX_TABS.filter(([k]) => counts[k] || k === "all" || k === filter).map(([k, l]) => `<button type="button" role="tab" class="pl${filter === k ? " on" : ""}" aria-selected="${filter === k}" style="--t:${TRAY[k]}" data-f="${k}">${pic(TRAY_IC[k] || "mail", "", { size: "big" })}<b>${counts[k]}</b><span>${k === "awaiting" ? "Waiting for reply" : k === "all" ? "Everyone" : l}</span></button>`).join("")}</div>
    ${items.length ? `<div class="ib${items.length > 1 ? "" : " one"}">${items.length > 1 ? `<nav class="dis" aria-label="Conversations">${items.map((it) => { const last = it.messages[it.messages.length - 1], [say, c] = stand(it), on = sel && it.company.id === sel.company.id;
      return `<a class="di cv${on ? " selected" : ""}" href="#/inbox?f=${filter}&c=${it.company.id}"${on ? ' aria-current="true"' : ""}>${face({ name: it.company.name }, "avatar")}<span class="di-t"><b>${esc(it.company.name)}${it.company.is_demo ? ' <em class="tag demo">Demo</em>' : ""}</b><small>${last.direction === "out" ? "You: " : ""}${esc(last.body.replace(/\s+/g, " ").slice(0, 70))}</small><span class="cv-s" style="--q:${c}">${esc(say)}<time>${relTime(last.created_at)}</time></span></span></a>`;
    }).join("")}</nav>` : ""}<div id="conv"></div></div>`
      : `<section class="card"><div class="work-body single">${empty({ ic: "inbox", title: filter === "all" ? "No conversations yet" : "Nothing here", text: filter === "all" ? "Approved emails you send appear here, along with prospects' replies." : "Try another pile." })}</div></section>`}`);
  $$("[data-f]").forEach((b) => b.onclick = () => location.hash = `#/inbox?f=${b.dataset.f}`);
  if (!sel) { state.live = null; return; }
  const c = sel.company;
  const reload = () => pageInbox(main, { ...r, query: { f: filter, c: c.id } });
  const canFollow = ["sent", "follow_up_due", "nurture"].includes(c.status) && !sel.pending_drafts.length;
  const li = sel.last_inbound, dr = await withFreshTimes(sel.pending_drafts.find((p) => p.kind === "reply") || sel.pending_drafts[0]);
  if (!$("#conv")) return; // another page was opened meanwhile
  const times = dr ? offeredTimes(dr.body) : [], held = dr?.meeting && dr.meeting.status !== "cancelled" ? dr.meeting : null;
  const sending = dr && outbox.has(`d${dr.id}`);
  // the conversation as three steps: what they said, your answer, and what happens after it
  const step = (n, title, inner, side = "") => `<section class="fp-s"><span class="fp-no">${n}</span><div><div class="fp-h"><h4>${title}</h4>${side}</div>${inner}</div></section>`;
  const lastIn = [...sel.messages].reverse().find((m) => m.direction === "in"), lastOut = [...sel.messages].reverse().find((m) => m.direction === "out");
  const first = (c.contact?.name || "They").split(" ")[0], sureOf = li?.confidence != null ? `, ${pct(li.confidence)} sure` : "";
  const quote = (m) => `<div class="say">${face({ name: m.direction === "in" ? c.contact?.name || c.name : "Alex Sprinto" }, "avatar")}<div class="say-b"><p class="pre">${esc(m.body)}</p><time>${fmtDateTime(m.created_at)}${m.delivery === "inbound-simulated" ? ", simulated reply" : m.delivery === "simulated" ? ", simulated send" : ""}</time></div></div>`;
  const one = lastIn ? step(1, `${esc(first)} replied`, `${quote(lastIn)}${li?.classification ? `<p class="mean">${icon("check", "sm")}<span>The agent read this as <b>${esc((CLASS_LABEL[li.classification] || li.classification).toLowerCase())}</b>${sureOf}${li.why_words ? `, because they wrote “${esc(li.why_words)}”` : ""}</span></p>${li.doubt ? `<p class="mean pv-doubt">${icon("alert", "sm")}<span>It was not certain, so it left this to you: ${esc(li.doubt.charAt(0).toLowerCase() + li.doubt.slice(1))}</span></p>` : ""}` : '<p class="mean">The agent is reading this now</p>'}`)
    : step(1, "You wrote first", `<p>${lastOut ? `“${esc(lastOut.subject || "Your email")}”, sent ${relTime(lastOut.created_at)}. No reply yet.` : "Nothing sent yet."}</p>`);
  const two = dr ? step(2, dr.kind === "reply" ? "Your answer is ready" : "A follow-up is ready", `<div class="ans">
      ${held ? `<div class="tps"><p>${held.status === "tentative" ? "This time is held until you send" : "This time is confirmed"}</p><div>${timePage(fmtIST(held.start_utc), true)}</div></div>` : times.length ? `<div class="tps"><p>${times.length > 1 ? `${esc(first)} picks one of these` : "The time you offer"}</p><div>${times.map((t) => timePage(t)).join("")}</div></div>` : ""}
      <div class="ans-l pre">${esc(dr.body)}</div>
      ${sending ? "" : checkList(dr.checks)}
      ${sending ? `<p class="mean">${icon("send", "sm")}<span>Sending now.</span></p>`
        : `<div class="ans-a"><button class="btn primary big3d" id="send-ans">${icon("send")}<span>${held && held.status === "tentative" ? `Send & book ${esc(fmtIST(held.start_utc).replace(" IST", ""))}` : `Send to ${esc(first)}`}</span></button><a class="btn k3" href="#/approvals?draft=${dr.id}">${icon("edit", "sm")}Edit first</a></div>`}</div>`)
    : step(2, c.opted_out ? "They opted out" : canFollow ? "No answer yet" : "Nothing to answer", c.opted_out ? "<p>Nothing more will be sent to them.</p>" : canFollow ? `<p>Give them a gentle nudge. You review it before it goes.</p><button class="btn k3" id="fu">${icon("edit", "sm")}Draft a follow-up</button>` : "<p>You are up to date with this person.</p>");
  const three = step(3, "What happens next", `<p><b>${esc(c.next_action || "Nothing planned")}</b>${c.follow_up_due ? `, follow-up due ${relTime(c.follow_up_due)}` : ""}</p><div class="next-a">${sel.pending_drafts.filter((p) => p.id !== dr?.id).map((p) => `<a class="btn k3" href="#/approvals?draft=${p.id}">${icon("mailcheck", "sm")}Review ${KIND_LABEL[p.kind].toLowerCase()}</a>`).join("")}
      ${c.opted_out ? "" : `<button class="btn k3" id="sim">${icon("inbox", "sm")}Simulate a reply</button>`}${c.is_demo ? `<button class="btn k3" id="again">${icon("refresh", "sm")}Start again</button>` : ""}</div>`);
  $("#conv").innerHTML = `<section class="card cvx"><header class="cvx-h">${face({ name: c.contact?.name || c.name }, "avatar")}<div><h3>${esc(c.contact?.name || c.name)}</h3><p>${c.contact?.title ? `${esc(c.contact.title)}, ` : ""}<a class="link" href="#/company/${c.id}">${esc(c.name)}</a> ${demoTag(c)}</p></div>${c.status === "meeting_booked" ? '<span class="pill green">Meeting booked</span>' : ""}</header>
    <div class="fp">${one}${two}${three}</div>
    <details class="how3 convo"${state.convoOpen ? " open" : ""}><summary><span>Whole conversation <b class="n3">${sel.messages.length}</b></span>${icon("chevron", "sm")}</summary>${thread(sel.messages)}</details></section>`;
  $(".convo").ontoggle = (e) => { state.convoOpen = e.currentTarget.open; };
  const fixing = dr && { id: dr.id, contact_id: dr.contact_id, contact: c.contact, company: c };
  $$(".ans [data-fix]").forEach((b) => b.onclick = () => withBusy(b, () => runFix(fixing, dr.checks[+b.dataset.fix], { after: reload })));
  $("#send-ans")?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
    const stop = firstStop(dr.checks); if (stop) { if (await handleStop(dr, stop, reload)) return; toast(`${stop.title}. Fix it, then send.`, "error"); return; }
    const who = c.contact?.name || c.name, key = `d${dr.id}`;
    scheduleSend({ key, who, run: () => dr.status === "approved" ? api("POST", `/api/drafts/${dr.id}/send`) : api("POST", `/api/drafts/${dr.id}/approve`, { subject: dr.subject, body: dr.body, send: true }),
      onSent: (res) => { if (held) celebrateBooking({ company: c.name, start: held.start_utc, meetingId: held.id, simulated: held.simulated, note: "Answer sent · intro call confirmed" });
        else toast(`Answer sent to ${who}${res.delivery === "simulated" ? " (simulated: demo outbox)" : ""}.`); if (location.hash.startsWith("#/inbox")) reload(); },
      onUndo: () => { if (location.hash.startsWith("#/inbox")) reload(); } });
    reload();
  }));
  $("#sim")?.addEventListener("click", () => simulateReplyModal(c, reload));
  $("#again")?.addEventListener("click", () => restartPractice(c, () => { location.hash = "#/inbox?f=all"; }));
  $("#fu")?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => { const res = await api("POST", `/api/companies/${c.id}/follow-up`); toast("Follow-up drafted"); location.hash = `#/approvals?draft=${res.draft_id}`; }));
  state.live = async () => { if (sel.messages.some((m) => m.direction === "in" && !m.classification) || agentsBusy()) await reload(); };
}

// ------------------------------------------------------------------ Meetings
// A prep brief for an intro call. Nothing is invented: each line comes from the conversation, the research evidence or
// the ICP check, and carries a chip naming its source. The agenda and questions are labelled as the agent's suggestions.
const WHY_NOW_CATS = ["funding", "audit_prep", "hiring_sales", "expansion", "security_review", "hiring", "compliance"];
async function openBrief(m) {
  const d = await api("GET", `/api/companies/${m.company_id}`);
  const c = d.company, q = d.qualification, ct = d.contacts.find((x) => x.is_primary) || d.contacts[0];
  const src = (label, href) => href ? `<a class="src" href="${esc(href)}" target="_blank" rel="noopener">${esc(label)}</a>` : `<span class="src">${esc(label)}</span>`;
  const firstIn = d.messages.find((x) => x.direction === "in");
  const theirReply = [...d.messages].reverse().find((x) => x.direction === "in" && ["interested", "meeting_requested", "meeting_proposed", "reschedule_requested"].includes(x.classification)) || firstIn;
  const opener = firstIn ? [...d.messages].filter((x) => x.direction === "out" && x.id < firstIn.id).pop() : d.messages.find((x) => x.direction === "out");
  const snip = (t, n = 220) => { const x = (t || "").replace(/\s+/g, " ").trim(); return x.length > n ? x.slice(0, n).replace(/\s+\S*$/, "") : x; };
  const signals = d.evidence.filter((e) => e.kind === "fact" && WHY_NOW_CATS.includes(e.category)).sort((a, b) => WHY_NOW_CATS.indexOf(a.category) - WHY_NOW_CATS.indexOf(b.category)).slice(0, 4);
  const timing = signals.find((e) => !["funding", "compliance"].includes(e.category)) || signals[0];
  const crit = q?.criteria || [];
  const open = crit.filter((x) => x.status === "unknown" || x.status === "partial");
  const objections = d.messages.filter((x) => x.direction === "in" && ["objection", "product_question"].includes(x.classification));
  const day = (iso) => iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" }) : "";
  const sec = (title, rows) => rows.length ? `<section class="brief-sec"><h4>${title}</h4><ul>${rows.join("")}</ul></section>` : "";
  const li = (html, source) => `<li><span>${html}</span>${source || ""}</li>`;
  const why = [
    ...(opener ? [li(`You wrote: “${esc(snip(opener.body, 160))}”`, src(`Your email · ${day(opener.created_at)}`))] : []),
    ...(theirReply ? [li(`They replied: “${esc(snip(theirReply.body))}”`, src(`Their reply · ${day(theirReply.created_at)}`))] : []),
  ];
  const who = ct ? [li(`<b>${esc(ct.name)}</b>, ${esc(ct.title || "")}${ct.email ? ` · <span class="mono">${esc(ct.email)}</span>` : ""}`, src(ct.source === "manual" ? "Added by you" : `Contact search · ${pct(ct.confidence)} sure`, ct.profile_url))] : [];
  const account = [
    ...(c.product ? [li(`What they sell: ${esc(c.product)}`, src("Research"))] : []),
    ...(c.funding_stage && !signals.some((e) => e.category === "funding") ? [li(`Funding stage: <b>${esc(c.funding_stage)}</b>`, src("Research"))] : []),
    ...signals.map((e) => li(e.claim.toLowerCase().startsWith((CAT_LABEL[e.category] || e.category).toLowerCase()) ? esc(e.claim) : `${esc(CAT_LABEL[e.category] || e.category)}: ${esc(e.claim)}`, src(`${pagePath(e.source_url) || "Their site"} · ${day(e.observed_at)}`, e.source_url))),
    ...(q ? [li(`ICP score <b>${Math.round(q.score)}</b>: ${crit.filter((x) => x.status === "met").map((x) => esc(x.label)).join(", ") || "no criteria fully met"}`, src("ICP check"))] : []),
  ];
  const agenda = [
    li(timing ? `Open on their timing: ${esc(timing.claim)}` : "Open on why they replied, in their words", src("Agent suggestion")),
    li("Hear how they run compliance today: tools, people, the next audit date", src("Agent suggestion")),
    li("Show the one part of Sprinto that matches what they asked about, then agree a next step", src("Agent suggestion")),
  ];
  const questions = open.slice(0, 4).map((x) => li(`${esc(x.label)}? ${x.status === "unknown" ? "Their website didn't say." : "Only partly clear from their website."}`, src("Gap in the ICP check")));
  const risks = [
    ...objections.map((x) => li(`They raised ${x.classification === "objection" ? "an objection" : "a question"}: “${esc(snip(x.body, 140))}”`, src(`Their reply · ${day(x.created_at)}`))),
    ...(ct && !/verified/.test(ct.email_status || "") ? [li("Their email address isn't verified", src("Contact search"))] : []),
    ...(q && q.decision !== "qualified" ? [li(`Fit is “${esc(q.decision.replace("_", " "))}”, not qualified`, src("ICP check"))] : []),
  ];
  modal({ title: `Prep brief: ${m.company}`, ic: "doc", wide: true, confirm: "", cancel: "Close",
    desc: `${esc(fmtIST(m.start_utc))} · 30 min${m.contact_name ? ` · with ${esc(m.contact_name)}` : ""}. Every line names its source. Nothing here was sent to anyone.`,
    body: `<div class="brief">${sec("Why they booked", why) || '<p class="muted small">No emails on record for this company yet.</p>'}${sec("Who you're meeting", who)}${sec("The account", account)}
      ${sec("Suggested agenda", agenda)}${sec("Questions to ask", questions)}${sec("Watch out for", risks)}
      <div class="dlg-pick"><a class="btn k3" href="#/company/${c.id}">Open company</a><a class="btn k3" href="#/inbox?c=${c.id}">Open conversation</a></div></div>` });
}

async function pageMeetings(main, r, again = false) {
  const [data, companies, busy] = await Promise.all([api("GET", "/api/meetings"), api("GET", "/api/companies?status=sent,replied,meeting_pending,meeting_booked,nurture,follow_up_due&sort=name"), api("GET", "/api/calendar/busy?days=9")]);
  const now = Date.now();
  const upcoming = data.meetings.filter((m) => m.status !== "cancelled" && new Date(m.end_utc).getTime() > now);
  const past = data.meetings.filter((m) => !upcoming.includes(m));
  const rules = data.rules;
  const calPage = (iso) => { const f = (o) => new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", ...o }).format(new Date(iso));
    return `<span class="calp" aria-hidden="true"><i>${f({ month: "short" })}</i><b>${f({ day: "numeric" })}</b><small>${f({ weekday: "short" })}</small><span class="cp-f"></span></span>`; };
  const hmIST = (iso) => new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
  const inDays = (iso) => { const n = Math.round((Date.parse(istOf(iso).day) - Date.parse(istOf(new Date().toISOString()).day)) / 86400000); return n < 0 ? "" : n === 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days`; };
  const meetingRow = (m, actions = true) => `<article class="call ${m.status}">${calPage(m.start_utc)}
    <div class="call-x"><h4><a href="#/company/${m.company_id}">${esc(m.company)}</a><span class="pill ${{ confirmed: "green", tentative: "amber", cancelled: "" }[m.status]}">${m.status === "tentative" ? "Waiting for them to confirm" : esc(MEETING_LABEL[m.status] || m.status)}</span></h4>
      <p class="call-t">${icon("calendar", "sm")}<span><b>${hmIST(m.start_utc)} to ${hmIST(m.end_utc)} IST</b>${actions && inDays(m.start_utc) ? `, ${inDays(m.start_utc)}` : ""}</span></p>
      ${m.contact_name ? `<p>${icon("user", "sm")}<span>${esc(m.contact_name)}${m.contact_title ? `, ${esc(m.contact_title)}` : ""}</span></p>` : ""}
      ${m.status !== "cancelled" ? `<p>${icon("check", "sm")}<span>${m.booked_by === "prospect" ? "They picked this time themselves" : "You booked this"}${m.invited_at ? ", invitation sent" : ""}</span></p>` : ""}${m.video_link && actions ? `<p>${icon("external", "sm")}<a class="link" href="${esc(m.video_link)}" target="_blank" rel="noopener">Join the video call</a></p>` : ""}
      ${m.is_demo || m.simulated ? `<p class="call-d">${m.simulated ? "Demo calendar: no real invite was sent" : "Demo company"}</p>` : ""}</div>
    ${actions && m.status !== "cancelled" ? `<div class="call-a"><button class="btn k3 primary" data-brief="${m.id}">${icon("file", "sm")}Prep brief</button><button class="btn k3" data-resched="${m.id}">${icon("clock", "sm")}Reschedule</button><button class="btn k3 danger" data-cancelm="${m.id}">${icon("x", "sm")}Cancel call</button></div>` : ""}</article>`;
  const mtab = state.mtTab === "past" && past.length ? "past" : "upcoming";
  requestAnimationFrame(() => { if (!animateOK()) return; const io = new IntersectionObserver((es) => es.forEach((x, i) => { if (x.isIntersecting) { io.unobserve(x.target); setTimeout(() => x.target.classList.add("go"), i * 130 + 120); } }), { threshold: .8 }); $$(".call .calp", main).forEach((x) => io.observe(x)); });
  const nextUp = upcoming.filter((m) => m.status !== "tentative").sort((a, b) => new Date(a.start_utc) - new Date(b.start_utc))[0];
  const upNext = nextUp ? `<section class="card upnext" aria-label="Your next call"><div class="un-main"><div class="k">Up next</div>
      <div class="un-who">${esc(nextUp.company)}${nextUp.is_demo ? ' <span class="tag demo">Demo</span>' : ""}</div>
      <div class="un-when">${esc(fmtIST(nextUp.start_utc))} · 30 min${nextUp.contact_name ? ` · ${esc(nextUp.contact_name)}${nextUp.contact_title ? `, ${esc(nextUp.contact_title)}` : ""}` : ""}</div></div>
    <div class="un-count" id="un-count" aria-live="off"></div>
    <div class="un-act"><button class="btn primary" data-brief="${nextUp.id}">${icon("file")}Open prep brief</button><a class="btn" href="#/company/${nextUp.company_id}">Open company</a></div></section>` : "";
  main.innerHTML = page(head("Meetings", upcoming.length ? `Next intro call: ${esc(upcoming[0].company)}, ${fmtIST(upcoming[0].start_utc)}.` : "Intro calls the agent arranged. Every time is checked against your scheduling rules before anything is held."),
    `${upNext}<div class="summary">
      <section class="card feature wk-card" aria-label="Your next five working days"><div class="feature-head"><div><div class="k">Your next 5 working days</div><div class="v">${upcoming.length} <small class="faint" style="font-size:14px;font-family:var(--font);letter-spacing:0">${upcoming.length === 1 ? "meeting" : "meetings"} booked</small></div></div>
          <ul class="wk-lg" aria-label="What the colours mean"><li class="meet"><i></i>Meeting</li><li class="tent"><i></i>Tentative</li><li class="busy"><i></i>Busy</li><li class="free"><i></i>Free</li><li class="now"><i></i>Now</li></ul></div>
        <div id="week3d" class="wk-host"></div>
        ${upcoming.some((m) => m.status === "confirmed") ? '<p class="drag-hint small muted">Drag a green call to another time to move it. You confirm before anything changes.</p>' : ""}<p class="rules-line">30 min · Mon–Fri · 10:00–18:00 IST · ${rules.buffer_minutes}-min gap · ${rules.min_lead_hours} h notice · ${data.calendar.simulated ? "demo calendar" : esc(data.calendar.label)} · <a class="link" href="#/settings">Change rules</a></p></section>
      <section class="card"><div class="card-head"><h3>Book a meeting</h3></div><div class="card-body bk">
        ${companies.length ? `<div class="field"><label for="bk-co">Who is the call with?</label><select id="bk-co" class="select">${companies.filter((x) => !x.opted_out).map((x) => `<option value="${x.id}">${esc(x.name)}${x.is_demo ? " (demo)" : ""}</option>`).join("")}</select></div>
        <div class="field"><span class="label" id="bk-dl">Pick a day</span><div class="bk-days" id="bk-days" role="group" aria-labelledby="bk-dl"><span class="hint">Finding free times</span></div></div>
        <div class="field"><span class="label" id="bk-tl">Pick a time (IST)</span><div id="bk-times" role="group" aria-labelledby="bk-tl"></div>
          <details class="bk-more"><summary>${icon("calendar", "sm")}Need a later date?</summary><input id="bk-custom" type="datetime-local" class="input" step="1800" aria-label="Another date and time, IST"></details></div>
        <div id="bk-check" aria-live="polite"></div><button class="btn primary bk-go" id="bk-go">${icon("calendar")}<span>Book a call</span></button>`
        : '<p class="muted small">Meetings can be booked once you have contacted a prospect.</p>'}</div></section>
    </div>
    <section class="card work"><div class="work-tabs" role="tablist"><button role="tab" data-mt="upcoming" class="${mtab === "upcoming" ? "active" : ""}">Upcoming <span class="n">${upcoming.length}</span></button>${past.length ? `<button role="tab" data-mt="past" class="${mtab === "past" ? "active" : ""}">Past and cancelled <span class="n">${past.length}</span></button>` : ""}</div>
      <div class="work-head"><h3>${mtab === "upcoming" ? "Upcoming intro calls" : "Past and cancelled"}</h3></div>
      <div class="calls">${(mtab === "upcoming" ? upcoming : past).map((m) => meetingRow(m, mtab === "upcoming")).join("") || empty({ ic: "calendar", title: "No upcoming meetings", text: "When a prospect agrees to talk, the agent proposes rule-checked times and holds the slot. Reply drafts with times appear in Approvals." , actions: '<a class="btn" href="#/inbox">Open inbox</a>' })}</div></section>`);
  $$("[data-mt]").forEach((b) => b.onclick = () => { state.mtTab = b.dataset.mt; pageMeetings(main, null, true); });
  $$("[data-brief]").forEach((b) => b.onclick = () => withBusy(b, () => openBrief(data.meetings.find((x) => x.id === +b.dataset.brief))));
  // drawn once with its free slots (loadSlots below) so the arrival plays cleanly; without a booking form, draw it now
  const reload = () => pageMeetings(main, null, true), draggable = () => weekDrag($("#week3d .wk3d"), upcoming, busy, rules, reload);
  if (!$("#bk-co")) { mountWeek($("#week3d"), busy, upcoming, [], { company: () => null, leadHours: rules.min_lead_hours, quiet: again }); draggable(); }
  // a live countdown to the next call: the one thing this page should make you aware of
  if (nextUp) {
    const tick = () => {
      const un = $("#un-count"); if (!un) { clearInterval(timer); return; }
      const msLeft = new Date(nextUp.start_utc) - Date.now();
      if (msLeft > 0) flipClock(un, msLeft, !again);
      else { un.dataset.shape = ""; un.removeAttribute("aria-label"); un.innerHTML = `<b class="live">${new Date(nextUp.end_utc) > new Date() ? "Happening now" : "Just ended"}</b>`; }
      $(".upnext")?.classList.toggle("soon", msLeft > 0 && msLeft < 900000);
    };
    const timer = setInterval(tick, 1000); tick();
  }

  let chosen = null, freeDays = null, bkDay = null;
  // what the week board needs to answer "can I book this time?" and to book from its popup
  const weekCtx = {
    leadHours: rules.min_lead_hours, quiet: again, freeDays: () => freeDays,
    company: () => $("#bk-co") ? { id: +$("#bk-co").value, name: ($("#bk-co").selectedOptions[0]?.textContent || "").replace(" (demo)", "") } : null,
    book: async (start) => {
      const co = weekCtx.company(), m = await api("POST", "/api/meetings", { company_id: co.id, start });
      state.justBooked = m.id;
      celebrateBooking({ company: co.name, start: m.start_utc || start, meetingId: m.id, simulated: m.simulated });
      pageMeetings(main, null, true);
    },
  };
  const who = () => weekCtx.company()?.name || "", dn = (k, o) => new Date(`${k}T12:00:00+05:30`).toLocaleDateString("en-GB", { timeZone: "Asia/Kolkata", ...o });
  const choose = (start, label) => { chosen = start; const go = $("#bk-go"); $("span", go).textContent = start ? `Book ${label} with ${who()}` : "Choose a time first"; go.classList.toggle("idle", !start); };
  const check = async (start) => {
    choose(null);
    const res = await api("POST", "/api/meetings/validate", { start, company_id: +$("#bk-co").value });
    $("#bk-check").innerHTML = res.valid ? `<div class="notice ok">${icon("check")}<div>${esc(res.label)} is free and follows every rule.</div></div>`
      : `<div class="notice error">${icon("alert")}<div><b>${esc(res.label)} can't be booked</b><div class="why-not">${res.violations.map((v) => `<span class="chip why-chip">${esc(v)}</span>`).join("")}</div><div class="small" style="margin-top:6px">Every time shown above already follows your rules.</div></div></div>`;
    if (res.valid) choose(start, res.label);
  };
  // the board shows the first free time of each day as an outline, plus the one you picked
  const board = () => {
    const outlines = freeDays.flatMap((d) => d.times.filter((t, i) => !i || t.start === chosen));
    mountWeek($("#week3d"), busy, upcoming, outlines.map((t) => ({ ...t, on: t.start === chosen })), weekCtx); draggable();
    $("#week3d .wk3d")?.addEventListener("select", (e) => pickTime(e.detail, false));
  };
  const drawTimes = () => {
    $("#bk-days").innerHTML = freeDays.map((d) => `<button type="button" class="key bk-d${d.day === bkDay ? " on" : ""}" data-bkday="${d.day}" aria-pressed="${d.day === bkDay}"${d.times.length ? "" : " disabled"}><i>${dn(d.day, { weekday: "short" })}</i><b>${dn(d.day, { day: "numeric" })}</b><small>${d.times.length ? `${d.times.length} free` : "Full"}</small></button>`).join("");
    const ts = freeDays.find((d) => d.day === bkDay)?.times || [], part = (name, list) => list.length ? `<div class="bk-p"><span>${name}</span><div>${list.map((t) => `<button type="button" class="key bk-t${t.start === chosen ? " on" : ""}" data-bktime="${esc(t.start)}" aria-pressed="${t.start === chosen}">${esc(t.time)}</button>`).join("")}</div></div>` : "";
    $("#bk-times").innerHTML = part("Morning", ts.filter((t) => t.time < "12:00")) + part("Afternoon", ts.filter((t) => t.time >= "12:00")) || '<span class="hint">No free times in the next eight working days. Pick a later date below.</span>';
    $$("[data-bkday]").forEach((b) => b.onclick = () => { bkDay = b.dataset.bkday; pickTime(freeDays.find((d) => d.day === bkDay).times[0].start); $(`[data-bkday="${bkDay}"]`)?.focus({ preventScroll: true }); });
    $$("[data-bktime]").forEach((b) => b.onclick = () => { pickTime(b.dataset.bktime); $(`[data-bktime="${CSS.escape(b.dataset.bktime)}"]`)?.focus({ preventScroll: true }); });
  };
  const pickTime = (start, redraw = true) => {
    const d = freeDays.find((x) => x.times.some((t) => t.start === start)); if (!d) return;
    bkDay = d.day; $("#bk-custom").value = ""; $("#bk-check").innerHTML = ""; choose(start, d.times.find((t) => t.start === start).label);
    drawTimes(); if (redraw) board();
  };
  const loadSlots = async () => {
    if (!$("#bk-co")) return;
    freeDays = await api("GET", `/api/meetings/free?company_id=${$("#bk-co").value}`);
    if (!$("#bk-days")) return;
    const first = freeDays.find((d) => d.times.length);
    if (first) pickTime(first.times[0].start); else { choose(null); drawTimes(); board(); }
  };
  if ($("#bk-co")) {
    $("#bk-co").onchange = () => { $("#bk-check").innerHTML = ""; loadSlots(); };
    $("#bk-custom").onchange = (e) => { if (!e.target.value) return; $$("#bk-times .on").forEach((x) => x.classList.remove("on")); check(e.target.value); };
    $("#bk-go").onclick = (e) => {
      if (!chosen) { ($("#bk-times .key") || $("#bk-custom")).focus(); return; }
      withBusy(e.currentTarget, () => weekCtx.book(chosen));
    };
    loadSlots();
  }
  $$("[data-cancelm]").forEach((b) => b.onclick = () => modal({ title: "Cancel this meeting?", danger: true, confirm: "Cancel meeting", cancel: "Keep it",
    body: `<div class="field"><label for="cr">Reason (optional)</label><input id="cr" class="input"></div>`,
    onConfirm: async (ov) => { await api("POST", `/api/meetings/${b.dataset.cancelm}/cancel`, { reason: $("#cr", ov).value }); toast("Meeting cancelled"); pageMeetings(main, null, true); } }));
  $$("[data-resched]").forEach((b) => b.onclick = () => pickNewTime(data.meetings.find((x) => x.id === +b.dataset.resched), () => pageMeetings(main, null, true)));
  state.live = null;
}

// Word-level changes between two texts: removed words struck through, added words highlighted.
function wordDiff(a, b) {
  const A = String(a).split(/(\s+)/), B = String(b).split(/(\s+)/), n = A.length, m = B.length;
  if (n * m > 400000) return esc(b);
  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) dp[i][j] = A[i] === B[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  let i = 0, j = 0, out = "";
  while (i < n && j < m) {
    if (A[i] === B[j]) { out += esc(A[i]); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) out += `<del>${esc(A[i++])}</del>`;
    else out += `<ins>${esc(B[j++])}</ins>`;
  }
  while (i < n) out += `<del>${esc(A[i++])}</del>`;
  while (j < m) out += `<ins>${esc(B[j++])}</ins>`;
  return out.replace(/<\/del>(\s*)<del>/g, "$1").replace(/<\/ins>(\s*)<ins>/g, "$1");
}

// ------------------------------------------------------------------ boot
const PAGES = { overview: pageOverview, discovery: pageDiscovery, pipeline: pagePipeline, company: pageCompany, approvals: pageApprovals, inbox: pageInbox, meetings: pageMeetings, activity: pageActivity, learning: pageLearning, integrations: pageIntegrations, settings: pageSettings };
window.addEventListener("hashchange", route);
window.addEventListener("beforeunload", (e) => { if (state.dirty || outbox.size) { e.preventDefault(); e.returnValue = ""; } });
// What each page asks for first. Must match the addresses the pages use, otherwise the early answer is just not used.
const FIRST_ASKS = {
  overview: () => ["/api/overview", "/api/results"], approvals: () => ["/api/drafts?status=draft,approved,unconfirmed"], inbox: () => ["/api/inbox?filter=all"],
  pipeline: (r) => (Object.keys(r.query).length || smallScreen() || (localStorage.getItem("sprinto.pipeView") || "board") !== "board" ? [] : ["/api/companies?sort=recent&moves=true"]),
  company: (r) => (r.id ? [`/api/companies/${r.id}`] : []), learning: () => ["/api/learning"], integrations: () => ["/api/integrations", "/api/problems"],
  meetings: () => ["/api/meetings", "/api/calendar/busy?days=9"], activity: () => ["/api/agents", "/api/activity/runs?limit=400"], settings: () => ["/api/settings", "/api/trust", "/api/learning"],
};
const askFor = (hash) => { const r = parseRoute(hash); askEarly(FIRST_ASKS[r.name]?.(r) || []); };
// Resting on a link for a moment is a good sign it will be clicked: by then the page is already on its way.
let restTimer = null;
document.addEventListener("pointerover", (e) => {
  const a = e.target.closest?.('a[href^="#/"]'); clearTimeout(restTimer);
  if (a && e.pointerType !== "touch" && a.getAttribute("href") !== location.hash) restTimer = setTimeout(() => askFor(a.getAttribute("href")), 70);
});
(async () => {
  syncDrawerMode();
  $("#main").innerHTML = `<div class="page">${skeleton(5)}</div>`;
  askFor(location.hash); // together with the menu's numbers, not after them
  await refreshMeta(); await route();
})();
