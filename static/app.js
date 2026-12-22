/* Sprinto Growth Agent — single-page frontend (no build step, no framework). */
"use strict";

// ------------------------------------------------------------------ utilities
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const ICONS = {
  home: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/>',
  radar: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12 18 6"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r=".8"/><circle cx="3.5" cy="12" r=".8"/><circle cx="3.5" cy="18" r=".8"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  mailcheck: '<path d="M21 12V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h8"/><path d="m3 7 9 6 9-6"/><path d="m16 19 2 2 4-4"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5h13L22 12v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z"/>',
  calendar: '<rect x="3" y="4.5" width="18" height="16.5" rx="2"/><path d="M16 3v3M8 3v3M3 10h18"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  memory: '<path d="M4 19.5V5a2 2 0 0 1 2-2h12v15H6a2 2 0 0 0-2 2zm0 0A2 2 0 0 0 6 22h12"/><path d="M9 7h5M9 11h5"/>',
  plug: '<path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  external: '<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.64-6.36L21 8"/><path d="M21 3v5h-5"/>',
  play: '<path d="m7 4 13 8-13 8z"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="1.5"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  trash: '<path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/>',
  edit: '<path d="M12 20h9M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  send: '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
  wand: '<path d="m15 4 5 5M4 20 15 9M18 2v2M22 6h-2M14 2l.5 1.5M20 10l1.5.5"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  tool: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.5-.5-.5-2.5z"/>',
  flag: '<path d="M4 22V4M4 4h12l-2 4 2 4H4"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  sparkle: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
  dots: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  back: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  filter: '<path d="M3 5h18M7 12h10M10 19h4"/>',
  panel: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
};
const icon = (n, cls = "") => `<svg class="svg ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ""}</svg>`;

async function api(method, path, body, opts = {}) {
  const init = { method, headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
  if (method !== "GET") state.settle = 3; // work may have been queued: keep refreshing for a few ticks
  let res;
  try { res = await fetch(path, init); }
  catch { throw Object.assign(new Error(method === "GET" ? "Can't reach the server. Check your connection, then try again."
    : "Can't reach the server, so this wasn't saved. Check your connection, then try again."), { network: true }); }
  let data = null;
  const text = await res.text();
  try { data = text ? JSON.parse(text) : null; } catch { data = { detail: text }; }
  if (!res.ok) {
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
    .then((r) => { pumping = false; if (r.busy && document.visibilityState === "visible") pump(); });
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

// The button you pressed confirms the result itself ("Sent ✓") before the item leaves: a clear, satisfying finish.
async function doneMorph(btn, label) {
  if (!btn?.isConnected) return;
  btn.style.minWidth = `${btn.offsetWidth}px`;
  btn.classList.add("btn-done"); btn.disabled = true;
  btn.innerHTML = `<svg class="svg done-check" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg><span>${esc(label)}</span>`;
  await new Promise((r) => setTimeout(r, reducedMotion() ? 300 : 560));
}

function modal({ title, desc = "", body = "", confirm = "Confirm", cancel = "Cancel", danger = false, wide = false, onConfirm, onOpen }) {
  return new Promise((resolve) => {
    const ov = document.createElement("div");
    ov.className = "overlay";
    ov.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="modal-head"><h3>${esc(title)}</h3>${desc ? `<p>${desc}</p>` : ""}</div>
      ${body ? `<div class="modal-body">${body}</div>` : '<div style="height:16px"></div>'}
      <div class="modal-error error-text" style="padding:0 20px 8px"></div>
      <div class="modal-foot"><button class="btn" data-x>${esc(cancel)}</button>${confirm ? `<button class="btn ${danger ? "danger" : "primary"}" data-ok>${esc(confirm)}</button>` : ""}</div></div>`;
    document.body.appendChild(ov);
    const close = (v) => { ov.remove(); document.removeEventListener("keydown", onKey); resolve(v); };
    const onKey = (e) => { if (e.key === "Escape") close(null); };
    document.addEventListener("keydown", onKey);
    ov.addEventListener("mousedown", (e) => { if (e.target === ov) close(null); });
    $("[data-x]", ov).onclick = () => close(null);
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
    setTimeout(() => ($("input,textarea,select", ov) || ok || $("[data-x]", ov))?.focus(), 30);
  });
}

function openMenu(anchor, items) {
  $$(".menu").forEach((m) => m.remove());
  const m = document.createElement("div");
  m.className = "menu";
  m.innerHTML = items.map((it, i) => it.hint ? `<div class="hint small">${esc(it.hint)}</div>` :
    `<button data-i="${i}" ${it.disabled ? "disabled style='opacity:.45'" : ""}>${it.icon ? icon(it.icon, "sm") : ""}${esc(it.label)}</button>`).join("");
  document.body.appendChild(m);
  const r = anchor.getBoundingClientRect();
  m.style.top = `${r.bottom + window.scrollY + 4}px`;
  m.style.left = `${Math.max(8, Math.min(r.left + window.scrollX, window.innerWidth - m.offsetWidth - 8))}px`;
  m.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-i]"); if (!b || b.disabled) return;
    m.remove(); items[+b.dataset.i].onClick?.();
  });
  setTimeout(() => document.addEventListener("click", function off(e) { if (!m.contains(e.target)) { m.remove(); document.removeEventListener("click", off); } }), 0);
}

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
// Play an exit animation (class from styles.css) and resolve when it ends; instant when motion is reduced.
function motionOut(el, cls) {
  return new Promise((resolve) => {
    if (!el || reducedMotion()) return resolve();
    let done = false; const end = () => { if (!done) { done = true; resolve(); } };
    el.addEventListener("animationend", end, { once: true }); setTimeout(end, 250);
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
const plural = (n, w) => `${n} ${n === 1 ? w : /[^aeiou]y$/.test(w) ? w.slice(0, -1) + "ies" : w + "s"}`;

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
    case "needs_review": return at(1, "blocked", "Not enough public information — your call");
    case "disqualified": return at(1, "stopped", "Not a fit for the ICP");
    case "finding_contact": return at(2, "active", "Finding the decision-maker");
    case "qualified": return at(1, "waiting", "Qualified. No email lookup yet: it is outside the search's top picks");
    case "contact_missing": return at(2, "blocked", "No contact found — add one");
    case "drafting": return at(3, "active", "Writing the first email");
    case "awaiting_approval": case "approved": return at(3, "you", "Draft waiting for your approval");
    case "rejected": return at(3, "blocked", "Draft rejected — regenerate or edit");
    case "sent": case "follow_up_due": case "nurture": return at(5, "waiting", s === "follow_up_due" ? "Follow-up due" : s === "nurture" ? "Out of office — follow up later" : "Waiting for a reply");
    case "replied": case "meeting_pending": return at(5, "you", "Prospect replied — next step is yours");
    case "meeting_booked": return at(6, "done", "Intro call booked");
    case "closed_lost": return at(5, "stopped", "Not interested — closed");
    case "opted_out": return at(5, "stopped-red", "Opted out — no further contact");
    case "failed": case "cancelled": return at(FAILED_AT[c.failed_stage] ?? 0, s === "failed" ? "failed" : "blocked", s === "failed" ? "A step failed — retry it" : "Run cancelled — resume it");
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
// A 0–100 score as a crisp vector gauge: tick ring, gradient arc with round ends, and a marker at the
// qualification threshold, so you see how far above or below the bar a company sits. The arc sweeps in once.
let ringSeq = 0;
function ring(v, label, cls = "", threshold = 65) {
  if (v == null) return "";
  // Same colour language as the score bars: green = qualifies, amber = within 15 of the bar, grey = below.
  // The pass mark sits OUTSIDE the ring as a small notch labelled with its value, so nothing crosses the number.
  const val = Math.max(0, Math.min(100, v)), id = `rg${++ringSeq}`, R = 50, C = 2 * Math.PI * R, gap = Math.round(val) - threshold;
  const tone = gap >= 0 ? "in" : gap >= -15 ? "near" : "out";
  const ta = (threshold / 100) * 2 * Math.PI - Math.PI / 2, pt = (r) => [(60 + r * Math.cos(ta)).toFixed(2), (60 + r * Math.sin(ta)).toFixed(2)];
  const [x1, y1] = pt(56), [x2, y2] = pt(63), [lx, ly] = pt(72);
  return `<div class="ring v2 tone-${tone} ${cls}" role="img" aria-label="${esc(label)} ${Math.round(val)} out of 100; qualifies at ${threshold}">
    <svg viewBox="-14 -14 148 148" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" class="g1"/><stop offset="1" class="g2"/></linearGradient></defs>
      <circle class="track" cx="60" cy="60" r="${R}"/>
      <circle class="arc" cx="60" cy="60" r="${R}" stroke="url(#${id})" style="--c:${C.toFixed(2)};--off:${(C * (1 - val / 100)).toFixed(2)}" transform="rotate(-90 60 60)"/>
      <line class="thr" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/><text class="thr-t" x="${lx}" y="${ly}" text-anchor="middle" dominant-baseline="middle">${threshold}</text></svg>
    <div class="ring-c"><div class="n" data-count="${Math.round(val)}">${Math.round(val)}</div><div class="k">${esc(label)}</div></div></div>`;
}

// ---- 3D scenes (real CSS 3D boxes): the pipeline funnel and the deal staircase share one engine.
// Each scene sways gently around its readable angle; drag it (or use the arrow keys) to turn it all the way round.
// Labels are billboards: they undo the scene's rotation so they always face the viewer.
function scene3d(items, { G, W, D, PAD = 26, cls = "", label, floorLabels = false, gap = 0 }) {
  const fw = (items.length - 1) * G + W + PAD * 2, fd = D + PAD * 2 + (floorLabels ? 34 : 0);
  // column guide lines on the floor, one at each column edge, so every stage reads as its own column
  const cols = Array.from({ length: items.length + 1 }, (_, i) => `<i class="col-line" style="left:${PAD + i * G - (G - W) / 2}px;top:${PAD - 8}px;height:${D + 16}px"></i>`).join("");
  const towers = items.map((it, i) => `<div class="tower ${it.cls || ""} ${it.h > 3 ? "" : "zero"}" style="left:${PAD + i * G}px;top:${PAD}px;width:${W}px;height:${D}px;--h:${it.h}px;--i:${i}">
      <i class="f-back"></i><i class="f-left"></i><i class="f-front"></i><i class="f-right"></i><i class="f-top"></i><i class="pool"></i>
      ${it.bill === false ? "" : `<i class="leader" style="--l:${it.lead}px"></i>
      <div class="bill" style="--l:${it.lead}px"><div class="bill-in">${it.value != null ? `<b data-count="${it.value}">${it.value}</b>` : ""}<span>${esc(it.billText ?? it.label)}</span></div></div>`}
      ${floorLabels ? `<div class="flab" style="top:${D + 26}px"><div class="bill-in"><span>${esc(it.label)}</span></div></div>` : ""}</div>`).join("");
  return `<div class="sky3d ${cls}" role="img" tabindex="0" aria-label="${esc(label)}. Drag or use the arrow keys to rotate.">
    <div class="stage3d" style="--fw:${fw}px;--fd:${fd}px"><div class="floor3d" style="width:${fw}px;height:${fd}px"><i class="floor-edge"></i>${cols}${towers}</div></div></div>`;
}

function mount3d(host, html, { key, spin = 14, start = -28, rx = 62, natural = 520, tall = 330, maxH = null, lift = 50 }) {
  host.innerHTML = html;
  const sky = $(".sky3d", host), stage = $(".stage3d", host);
  state.angles = state.angles || {};
  let angle = state.angles[key] ?? start, tilt = rx, dragging = null, last = performance.now(), idleUntil = 0;
  let box = { w: 600, h: 300 };
  const fwPx = parseFloat(stage.style.getPropertyValue("--fw")) || natural;
  const fdPx = parseFloat(stage.style.getPropertyValue("--fd")) || 80;
  // Camera that follows the turn: at every angle, scale to the largest size whose footprint still fits the card,
  // so the scene fills the space face-on and eases back when its long side swings towards you.
  const frame = () => {
    if (maxH == null) { stage.style.setProperty("--fit", Math.max(0.4, Math.min(1.45, box.w / natural, box.h / tall)).toFixed(3)); return; }
    const a = (angle * Math.PI) / 180, t = (tilt * Math.PI) / 180;
    const wA = Math.abs(fwPx * Math.cos(a)) + Math.abs(fdPx * Math.sin(a));
    const dA = Math.abs(fwPx * Math.sin(a)) + Math.abs(fdPx * Math.cos(a));
    const up = (dA / 2) * Math.cos(t) + maxH * Math.sin(t) + lift, down = (dA / 2) * Math.cos(t) + 26;
    const k = Math.max(0.3, Math.min(1.35, (box.w - 28) / (wA * 1.04), box.h / (up + down)));
    stage.style.setProperty("--fit", k.toFixed(3));
    stage.style.top = `${((box.h - (up + down) * k) / 2 + up * k).toFixed(1)}px`;
  };
  const apply = () => {
    stage.style.setProperty("--rz", `${angle.toFixed(2)}deg`); stage.style.setProperty("--rx", `${tilt.toFixed(2)}deg`); state.angles[key] = angle % 360;
    const face = Math.abs(Math.cos((angle * Math.PI) / 180)); // 1 = row faces you, 0 = row seen end-on
    stage.style.setProperty("--lab", Math.max(0, Math.min(1, (face - 0.3) / 0.35)).toFixed(2));
    frame();
  };
  const fit = () => { box = { w: sky.clientWidth, h: sky.clientHeight || 300 }; frame(); };
  fit(); apply(); new ResizeObserver(fit).observe(sky);
  if (animateOK()) $$("[data-count]", host).forEach((b) => { const v = +b.dataset.count; tween(1100, (k) => { b.textContent = Math.round(v * k); }); });
  else sky.classList.add("still");
  // Idle motion: a slow sway of ±22° around the readable, face-on angle, so every label stays legible (a full 360°
  // turn put labels edge-on half the time). Drag or the arrow keys still turn it all the way round; after you let go
  // it eases back to sway around the face-on angle. Off with reduced motion.
  let phase = 0;
  const tick = (t) => {
    if (!sky.isConnected) return;
    const dt = Math.min(64, t - last); last = t;
    if (!dragging && t > idleUntil && spin && !reducedMotion() && document.visibilityState === "visible") {
      phase += (dt / 1000) * (spin / 60);                       // a full sway every ~30-60 s, scaled by the scene's speed
      const target = start + Math.sin(phase * 2 * Math.PI) * 22;
      let diff = ((target - angle) % 360 + 540) % 360 - 180;      // shortest way back after a drag
      angle += diff * Math.min(1, dt / 400);
      apply();
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  // a press that barely moves is a click on whatever is under the pointer (e.g. a free slot), not a drag
  sky.addEventListener("pointerup", (e) => {
    if (!dragging || Math.hypot(e.clientX - dragging.x, e.clientY - dragging.y) > 5) return;
    sky.releasePointerCapture?.(e.pointerId);
    const hit = document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-pick]");
    if (hit && sky.contains(hit)) sky.dispatchEvent(new CustomEvent("pick", { detail: hit.dataset.pick }));
  });
  sky.addEventListener("pointerdown", (e) => { dragging = { x: e.clientX, y: e.clientY, a: angle, t: tilt }; sky.setPointerCapture(e.pointerId); sky.classList.add("grabbing"); });
  sky.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    angle = dragging.a + (e.clientX - dragging.x) * 0.45;
    tilt = Math.max(40, Math.min(78, dragging.t - (e.clientY - dragging.y) * 0.25));
    apply();
  });
  const end = () => { if (dragging) { dragging = null; idleUntil = performance.now() + 2500; sky.classList.remove("grabbing"); } };
  sky.addEventListener("pointerup", end); sky.addEventListener("pointercancel", end);
  sky.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: -15, ArrowRight: 15 }[e.key], up = { ArrowUp: -4, ArrowDown: 4 }[e.key];
    if (step == null && up == null) return;
    e.preventDefault(); idleUntil = performance.now() + 4000;
    if (step) angle += step; if (up) tilt = Math.max(40, Math.min(78, tilt + up)); apply();
  });
}

// Meetings: the next five working days as a 3D board — days across, 10:00–18:00 IST down the depth.
// Busy time is a low grey block, a meeting a tall glowing column, a tentative hold an amber one.
const IST_PARTS = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
const istOf = (iso) => { const p = Object.fromEntries(IST_PARTS.formatToParts(new Date(iso)).map((x) => [x.type, x.value])); return { day: `${p.year}-${p.month}-${p.day}`, min: (+p.hour % 24) * 60 + +p.minute }; };
// Meetings: the next five working days as a readable week grid with depth. Days across, 10:00–18:00 IST down, laid
// out straight so times read like a calendar. Importance is height: a meeting stands up out of the board, a tentative
// hold a little lower, busy time sits almost flat, and free slots that pass every rule are dashed outlines you can
// click to book. The board tilts a few degrees toward the pointer so the depth reads; a newly booked meeting rises.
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
    cols[p.col].push(`<a class="wk-b ${tent ? "wk-tent" : "wk-meet"}${fresh ? " fresh" : ""}${m.id === nextId ? " next" : ""}" style="${p.style}" href="#/company/${m.company_id}" data-m="${m.id}" aria-haspopup="dialog" title="${tent ? "Tentative" : m.id === nextId ? "Next meeting" : "Meeting"}: ${esc(m.company)} ${hm(m.start_utc)}"><b>${esc(m.company)}</b><span>${hm(m.start_utc)}</span></a>`);
  }
  state.justBooked = null;
  const nowPct = today.min > START && today.min < END ? ((today.min - START) / SPAN * 100).toFixed(2) : null;
  const head = days.map((k) => { const dt = new Date(`${k}T12:00:00+05:30`), isToday = k === today.day;
    return `<div class="wk-day${isToday ? " today" : ""}"><span>${dt.toLocaleDateString("en-GB", { weekday: "short", timeZone: "Asia/Kolkata" })}</span><b>${dt.toLocaleDateString("en-GB", { day: "numeric", timeZone: "Asia/Kolkata" })}</b></div>`; }).join("");
  const hours = Array.from({ length: SPAN / 60 + 1 }, (_, i) => i < SPAN / 60
    ? `<button type="button" class="wk-hr" data-hour="${START + i * 60}" style="top:${(i * 60 / SPAN * 100).toFixed(3)}%" aria-haspopup="dialog" aria-label="Everything at ${String(10 + i).padStart(2, "0")}:00 this week">${String(10 + i).padStart(2, "0")}:00</button>`
    : `<span style="top:100%">18:00</span>`).join("");
  // one invisible cell per half hour: the browser's own 3D hit-testing then tells exactly which time was clicked
  const cells = Array.from({ length: SPAN / 30 }, (_, j) => `<i class="wk-cell" data-min="${START + j * 30}" style="top:${(j * 30 / SPAN * 100).toFixed(3)}%;height:${(30 / SPAN * 100).toFixed(3)}%"></i>`).join("");
  const intro = !host.dataset.mounted && !reducedMotion(); host.dataset.mounted = "1";
  host.innerHTML = `<div class="wk3d${intro ? " intro" : ""}" role="group" aria-label="Next five working days: ${plural(meetings.length, "meeting")}, busy time in grey${free.length ? ", free times you can pick as dashed outlines" : ""}">
    <div class="wk-board"><div class="wk-head"><span></span>${head}</div>
      <div class="wk-body"><div class="wk-hours">${hours}</div>${cols.map((c, i) => `<div class="wk-col${days[i] === today.day ? " today" : ""}" style="--i:${i}" data-day="${days[i]}">${cells}${days[i] === today.day && nowPct ? '<i class="wk-past" aria-hidden="true"></i>' : ""}${c.join("")}${days[i] === today.day && nowPct ? '<i class="wk-now" aria-hidden="true"><b></b></i>' : ""}</div>`).join("")}</div></div></div>`;
  const root = $(".wk3d", host), board = $(".wk-board", root);
  // "now" glides down the day in real time: one linear animation from this minute to 18:00, run by the compositor,
  // so it moves continuously and smoothly; the time already gone in today's column shades behind it
  const now = $(".wk-now", root), past = $(".wk-past", root);
  if (now) {
    const H = now.parentElement.clientHeight, startPx = (today.min - START) / SPAN * H, left = Math.max(1, (END - today.min) * 60000 - new Date().getSeconds() * 1000);
    const z = "translateZ(38px)";
    now.style.transform = `translateY(${startPx}px) ${z}`; past.style.transform = `scaleY(${startPx / H})`;
    if (!reducedMotion()) {
      now.animate([{ transform: `translateY(${startPx}px) ${z}` }, { transform: `translateY(${H}px) ${z}` }], { duration: left, easing: "linear", fill: "forwards" });
      past.animate([{ transform: `scaleY(${startPx / H})` }, { transform: "scaleY(1)" }], { duration: left, easing: "linear", fill: "forwards" });
    }
  }
  // Clicking anything opens a popup with its details and what you can do there.
  const dayName = (k) => new Date(`${k}T12:00:00+05:30`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
  const t2 = (min) => `${String(Math.floor(min / 60)).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`;
  const isoAt = (day, min) => `${day}T${t2(min)}:00+05:30`;
  const overlaps = (day, a, b) => (x) => { const s1 = istOf(x.start || x.start_utc), e1 = istOf(x.end || x.end_utc); return s1.day === day && s1.min < b && e1.min > a; };
  const rowMeeting = (m) => `<button type="button" class="wp-row" data-open-m="${m.id}"><i class="wp-dot ${m.status === "tentative" ? "tent" : "meet"}"></i><span><b>${esc(m.company)}</b><small>${hm(m.start_utc)}–${hm(m.end_utc)} · ${m.status === "tentative" ? "Tentative" : "Meeting"}</small></span></button>`;
  const rowBusy = (b) => `<div class="wp-row static"><i class="wp-dot busy"></i><span><b>${esc(b.title || "Busy")}</b><small>${hm(b.start)}–${hm(b.end)} · On your calendar</small></span></div>`;
  const bookBlock = (startIso) => {
    const co = ctx.company?.();
    if (!co) return `<p class="wp-note">Meetings can be booked once you have contacted a prospect.</p>`;
    return `<div class="wp-check" data-check="${esc(startIso)}"><span class="spinner"></span> Checking this time for ${esc(co.name)}…</div>`;
  };
  const runCheck = async (pop) => {
    const box = $("[data-check]", pop); if (!box) return;
    const start = box.dataset.check, co = ctx.company?.();
    try {
      const res = await api("POST", "/api/meetings/validate", { start, company_id: co.id });
      if (!pop.isConnected) return;
      box.outerHTML = res.valid
        ? `<div class="wp-ok">${icon("check", "sm")}<span>Free, and it follows every scheduling rule.</span></div><div class="wp-actions"><button class="btn primary sm" data-book="${esc(start)}">${icon("calendar", "sm")}Book with ${esc(co.name)}</button></div>`
        : `<div class="wp-bad">${icon("alert", "sm")}<div><b>Can't be booked:</b><ul>${res.violations.map((v) => `<li>${esc(v)}</li>`).join("")}</ul></div></div>`;
      $("[data-book]", pop)?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => { await ctx.book(start); closeWeekPop(); }));
    } catch (err) { if (pop.isConnected) box.outerHTML = `<div class="wp-bad">${icon("alert", "sm")}<span>${esc(err.message)}</span></div>`; }
  };
  const meetingPop = (m) => openWeekPop(root, `
      <div class="wp-head"><i class="wp-dot ${m.status === "tentative" ? "tent" : "meet"}"></i><div><h4>${esc(m.company)}</h4><p>${esc(dayName(istOf(m.start_utc).day))} · ${hm(m.start_utc)}–${hm(m.end_utc)} IST</p></div></div>
      <dl class="wp-dl">${m.contact_name ? `<dt>With</dt><dd>${esc(m.contact_name)}${m.contact_title ? `, ${esc(m.contact_title)}` : ""}</dd>` : ""}
        <dt>Status</dt><dd>${m.status === "tentative" ? "Tentative: waiting for the prospect to confirm" : "Confirmed"}</dd>
        <dt>Calendar</dt><dd>${m.simulated ? "Demo calendar (simulated; no real invite was sent)" : "Google Calendar"}</dd>
        <dt>Your time</dt><dd>${esc(new Date(m.start_utc).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" }))} (your timezone)</dd></dl>
      <div class="wp-actions"><a class="btn sm" href="#/company/${m.company_id}">Open company</a>${$(`[data-resched="${m.id}"]`) ? `<button class="btn sm" data-act="resched" data-id="${m.id}">Reschedule</button><button class="btn sm danger" data-act="cancel" data-id="${m.id}">Cancel</button>` : ""}</div>`);
  const cellPop = (day, min) => {
    const a = min, b = min + 30, here = [...meetings.filter(overlaps(day, a, b)).map(rowMeeting), ...busy.filter(overlaps(day, a, b)).map(rowBusy)];
    openWeekPop(root, `<div class="wp-head"><i class="wp-dot slot"></i><div><h4>${esc(dayName(day))}</h4><p>${t2(a)}–${t2(b)} IST · 30 min</p></div></div>
      ${here.length ? `<div class="wp-list">${here.join("")}</div>` : `<p class="wp-note">Nothing is scheduled at this time.</p>`}${bookBlock(isoAt(day, a))}`, runCheck);
  };
  const hourPop = (min) => {
    const rows = days.map((k) => { const items = [...meetings.filter(overlaps(k, min, min + 60)).map(rowMeeting), ...busy.filter(overlaps(k, min, min + 60)).map(rowBusy)];
      return `<div class="wp-day"><span class="wp-dk">${esc(new Date(`${k}T12:00:00+05:30`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", timeZone: "Asia/Kolkata" }))}</span>${items.join("") || '<span class="wp-free">Free</span>'}</div>`; }).join("");
    openWeekPop(root, `<div class="wp-head"><i class="wp-dot slot"></i><div><h4>${t2(min)}–${t2(min + 60)} this week</h4><p>Everything booked in this hour, day by day</p></div></div><div class="wp-week">${rows}</div>`);
  };
  root.addEventListener("click", (e) => {
    const m = e.target.closest("[data-m]"), bz = e.target.closest("[data-busy]"), fr = e.target.closest("[data-pick]"), hr = e.target.closest("[data-hour]"), col = e.target.closest(".wk-col");
    if (m) { e.preventDefault(); return meetingPop(meetings.find((x) => x.id === +m.dataset.m)); }
    if (bz) { const b = busy[+bz.dataset.busy], k = istOf(b.start).day;
      return openWeekPop(root, `<div class="wp-head"><i class="wp-dot busy"></i><div><h4>${esc(b.title || "Busy")}</h4><p>${esc(dayName(k))} · ${hm(b.start)}–${hm(b.end)} IST</p></div></div><p class="wp-note">This time is taken on your calendar, so the agent never offers it to prospects.</p>`); }
    if (fr) { const slot = free.find((x) => x.start === fr.dataset.pick) || { start: fr.dataset.pick }, k = istOf(slot.start).day;
      root.dispatchEvent(new CustomEvent("select", { detail: slot.start }));
      return openWeekPop(root, `<div class="wp-head"><i class="wp-dot slot"></i><div><h4>Free: ${esc(dayName(k))}</h4><p>${hm(slot.start)} IST · 30 min</p></div></div>${bookBlock(slot.start)}`, runCheck); }
    if (hr) return hourPop(+hr.dataset.hour);
    const cell = e.target.closest("[data-min]");
    if (col && cell) return cellPop(col.dataset.day, +cell.dataset.min);
  });
  // the board leans a few degrees toward the pointer (mouse only, never on touch or with reduced motion)
  if (!reducedMotion() && matchMedia("(hover: hover) and (pointer: fine)").matches) {
    let raf = 0;
    root.addEventListener("pointermove", (e) => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => {
      const r = root.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
      board.style.setProperty("--ry", `${(x * 7).toFixed(2)}deg`); board.style.setProperty("--rx", `${(14 - y * 6).toFixed(2)}deg`); }); });
    root.addEventListener("pointerleave", () => { cancelAnimationFrame(raf); board.style.removeProperty("--ry"); board.style.removeProperty("--rx"); });
  }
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
  document.body.appendChild(el);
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

// Overview: the funnel — one amber tower per stage, height = count.
function mountSkyline(host, funnel) {
  const max = Math.max(1, ...funnel.map((f) => f.value));
  const items = funnel.map((f, i) => ({ h: Math.round(Math.max(f.value ? 8 : 3, (f.value / max) * 150)), value: f.value, label: f.label, lead: 24 + (i % 3) * 44 })); // three label heights, so neighbours never share a line
  mount3d(host, scene3d(items, { G: 86, W: 44, D: 44, PAD: 30, label: `Pipeline funnel: ${funnel.map((f) => `${f.label} ${f.value}`).join(", ")}` }),
    { key: "funnel", spin: 12, start: -22, rx: 62, maxH: 150, lift: 96 });
}

// Company: the deal path as a staircase — lit steps are done, the glowing step is where the deal is now.
const STEP_TONE = { active: "accent", waiting: "accent", you: "blue", blocked: "amber", failed: "red", "stopped-red": "red", stopped: "grey", done: "green" };
function mountStairs(host, c) {
  const p = pathState(c);
  const items = PATH_STAGES.map((label, i) => {
    const st = p.mode === "done" || i < p.i ? "t-done" : i === p.i ? `t-here tone-${STEP_TONE[p.mode] || "accent"}` : "t-ghost";
    // only the current stage floats a label; every stage is named on the floor in front of its column
    return { h: 16 + i * 20, label, billText: "Now", lead: 30, cls: st, bill: i === p.i && p.mode !== "done" };
  });
  mount3d(host, scene3d(items, { G: 70, W: 70, D: 76, PAD: 22, cls: "stairs3d", floorLabels: true, label: `Deal stage ${p.i + 1} of ${PATH_STAGES.length}: ${PATH_STAGES[p.i]} — ${p.note}` }),
    { key: `stairs-${c.id}`, spin: 9, start: -24, rx: 60, maxH: 136, lift: 60 });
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
// Overview: what outreach turned into, per company: emailed → replied → interested → meeting, with the rate between
// each step and the biggest drop called out (where to look first). Doubles as the plain-text version of the funnel.
function outreachStrip(m) {
  const steps = [["Emailed", m.reached, "#/inbox"], ["Replied", m.replied_companies, "#/inbox?f=replied"],
    ["Interested", m.interested, "#/inbox?f=replied"], ["Meeting booked", m.meeting_companies, "#/meetings"]];
  if (!m.reached) {
    return `<div class="reach"><div class="reach-head"><span class="k">Outreach</span></div>
      <p class="reach-empty">No emails sent yet. Approve a draft and its company starts here.${m.awaiting_approval ? ` <a class="link" href="#/approvals">Review ${plural(m.awaiting_approval, "draft")}</a>` : ""}</p></div>`;
  }
  const rates = steps.map(([, n], i) => i && steps[i - 1][1] ? Math.round((100 * n) / steps[i - 1][1]) : null);
  const real = rates.filter((r) => r != null);
  const worst = real.length > 1 && Math.min(...real) < 100 ? rates.indexOf(Math.min(...real)) : -1;
  return `<div class="reach" role="group" aria-label="Outreach results">
    <div class="reach-head"><span class="k">Outreach</span><span class="small faint">Companies at each step, and how many moved on</span></div>
    <ol class="reach-steps">${steps.map(([label, n, href], i) => `<li class="${i === worst ? "worst" : ""}">
      ${rates[i] != null ? `<span class="reach-rate" title="${rates[i]}% of the step before"><span class="sr">${rates[i]}% moved on</span><span aria-hidden="true">${rates[i]}%</span>${i === worst ? '<em>Biggest drop</em>' : ""}</span>` : ""}
      <a href="${href}"><b>${n}</b><span>${label}</span></a></li>`).join("")}</ol></div>`;
}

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
  return `<span class="pill ${tone}" title="${demo ? "Demo directory value — not a real verification" : "Email verification status"}">${label}${demo ? " · demo" : ""}</span>`;
};
const VERDICT = { met: ["green", "Met"], partial: ["amber", "Partly met"], not_met: ["red", "Not met"], unknown: ["", "Unknown"] };
const verdictPill = (s) => `<span class="pill ${VERDICT[s]?.[0] || ""}">${VERDICT[s]?.[1] || s}</span>`;
const CLASS_TONE = { interested: "green", meeting_requested: "green", meeting_proposed: "green", reschedule_requested: "blue", objection: "amber", product_question: "blue", out_of_office: "", unclear: "amber", not_interested: "", unsubscribe: "red" };
const CLASS_LABEL = { interested: "Interested", not_interested: "Not interested", meeting_requested: "Meeting requested", meeting_proposed: "Time proposed", reschedule_requested: "Reschedule", objection: "Objection", product_question: "Product question", out_of_office: "Out of office", unclear: "Unclear", unsubscribe: "Unsubscribe" };
const classPill = (c) => c ? `<span class="pill ${CLASS_TONE[c] || ""}">${CLASS_LABEL[c] || c}</span>` : '<span class="pill blue live">Classifying</span>';
const MEETING_LABEL = { confirmed: "Confirmed", tentative: "Tentative", cancelled: "Cancelled" };
const KIND_LABEL = { initial: "First email", reply: "Reply", follow_up: "Follow-up" };
const engineTag = (e) => !e ? "" : e === "rules" ? '<span class="tag" title="Deterministic rules engine (no LLM configured)">Rules</span>' :
  e === "human" ? '<span class="tag">Human</span>' : `<span class="tag" title="Generated by ${esc(e)}">Claude</span>`;
const agentLabel = (a) => state.meta?.agent_labels?.[a] || a;

function empty({ ic = "info", title, text = "", actions = "" }) {
  return `<div class="empty"><div class="ico">${icon(ic)}</div><h3>${esc(title)}</h3>${text ? `<p>${text}</p>` : ""}${actions ? `<div class="actions">${actions}</div>` : ""}</div>`;
}
const skeleton = (n = 4) => `<div class="card"><div class="card-body">${Array.from({ length: n }, (_, i) => `<div class="skeleton sk-line" style="width:${90 - i * 12}%"></div>`).join("")}</div></div>`;

const EVENT_ICON = { decision: "check", tool: "tool", transition: "arrow", error: "alert", retry: "refresh", warning: "alert", approval: "user", gate: "shield", learning: "memory", run: "play" };
function eventRow(e, { showCompany = true } = {}) {
  return `<div class="event ${esc(e.kind)}"><div class="ico">${icon(EVENT_ICON[e.kind] || "info")}</div>
    <div><div class="who">${esc(agentLabel(e.agent))}${showCompany && e.company ? ` · <a class="link" href="#/company/${e.company_id}">${esc(e.company)}</a>` : ""}</div>
    <div class="what">${esc(e.summary)}</div></div><div class="when" title="${esc(fmtDateTime(e.ts))}">${relTime(e.ts)}</div></div>`;
}

// ------------------------------------------------------------------ app state & routing
const state = { meta: null, page: null, live: null, busy: false, dirty: false, settle: 0 };
// True while agents are working, and for a few polls after they stop or after the user queued work,
// so pages always pick up the final state even when a run finishes between two polls.
const agentsBusy = () => (state.meta?.active_tasks || 0) > 0 || state.settle > 0;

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
  root.classList.toggle("is-rail", desktopNav() && (tabletNav() || root.dataset.rail === "1"));
}

function renderNav(active) {
  const m = state.meta || {};
  const counts = { approvals: m.awaiting_approval, inbox: m.needs_attention };
  const prev = state.navCounts || {}; state.navCounts = counts;
  const link = ([key, label, ic]) => {
    const n = counts[key] || 0, on = active === key;
    const moved = prev[key] != null && n !== (prev[key] || 0) ? (n > (prev[key] || 0) ? "up" : "down") : "";
    const tip = n ? `${label}: ${n.toLocaleString()} ${key === "inbox" ? (n === 1 ? "reply" : "replies") : (n === 1 ? "item" : "items")} waiting on you` : label;
    return `<a href="#/${key}" class="sb-link${on ? " active" : ""}" data-key="${key}" data-tip="${esc(tip)}"${on ? ' aria-current="page"' : ""}>
      <span class="sb-ic">${icon(ic)}${n ? '<span class="sb-pip" aria-hidden="true"></span>' : ""}</span><span class="sb-fade sb-lbl">${label}</span>${n ? `<span class="sb-count ${moved}" aria-hidden="true">${n > 999 ? "999+" : n}</span><span class="sr">, ${n.toLocaleString()} waiting</span>` : ""}</a>`;
  };
  const navHtml = NAV_GROUPS.map(([g, items]) => `<div class="sb-group" role="group" aria-label="${g}"><div class="sb-gh" aria-hidden="true"><span class="sb-fade">${g}</span></div>${items.map(link).join("")}</div>`).join("");

  const ns = nextStep(m);
  const nextHtml = m.companies != null && ns.page !== active && active !== "overview" && !ns.calm
    ? `<a class="next-step sb-nextlink" href="${ns.href}" data-tip="Next: ${esc(ns.label)}" title="${esc(ns.why)}"><span class="sb-next-ic">${icon("arrow")}</span><span class="sb-fade"><span class="ns-k">Next</span>${esc(ns.label)}</span></a>` : "";
  if ($("#nextstep").dataset.html !== nextHtml) { $("#nextstep").innerHTML = nextHtml; $("#nextstep").dataset.html = nextHtml; }

  const dark = document.documentElement.dataset.theme === "dark", rail = document.documentElement.dataset.rail === "1";
  const live = (m.active_tasks || 0) > 0;
  const engine = m.llm?.available ? "Claude" : "Rules engine";
  const statusTip = live ? `Agents working: ${plural(m.active_tasks, "task")} running. Open agent activity` : `Agents idle · ${engine}${m.demo_companies ? " · demo data loaded" : ""}`;
  const footHtml = `<a class="sb-status${live ? " live" : ""}" href="#/activity" data-tip="${esc(statusTip)}" aria-label="${esc(statusTip)}">
      <span class="sb-sdot" aria-hidden="true"></span>
      <span class="sb-fade sb-st"><b>${live ? `Working on ${plural(m.active_tasks, "task")}` : "Agents idle"}</b><small>${live ? "Live · see activity" : `${engine}${m.demo_companies ? " · Demo data" : ""}`}</small></span>
      ${live ? '<span class="sb-fade sb-bar" aria-hidden="true"><i></i></span>' : ""}</a>
    <div class="sb-tools">
      <button class="sb-tool" id="theme-toggle" type="button" data-tip="${dark ? "Light theme" : "Dark theme"}" aria-label="${dark ? "Switch to light theme" : "Switch to dark theme"}" aria-pressed="${dark}">${icon(dark ? "sun" : "moon")}<span class="sb-fade">${dark ? "Light theme" : "Dark theme"}</span></button>
      <button class="sb-tool sb-railbtn" id="sb-rail" type="button" data-tip="${rail ? "Expand sidebar ( [ )" : "Collapse sidebar ( [ )"}" title="${rail ? "" : "Collapse to icons ( [ )"}" aria-label="${rail ? "Expand sidebar" : "Collapse sidebar to icons"}" aria-expanded="${!rail}" aria-controls="sidebar">${icon("panel")}</button>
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
  if (on) root.dataset.rail = "1"; else delete root.dataset.rail;
  syncRail();
  try { localStorage.setItem("sprinto-rail", on ? "1" : "0"); } catch { /* private mode */ }
  hideTip(true);
  $("#sidebar-foot").dataset.html = ""; renderNav(parseRoute().name === "company" ? "pipeline" : parseRoute().name);
  placeInd(true);
}
document.addEventListener("click", (e) => { if (e.target.closest("#sb-rail") && desktopNav() && !tabletNav()) setRail(document.documentElement.dataset.rail !== "1"); });
document.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable;
  if (e.key === "[" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey && !$(".overlay") && desktopNav() && !tabletNav()) { e.preventDefault(); setRail(document.documentElement.dataset.rail !== "1"); }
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

function parseRoute() {
  const [path, qs] = location.hash.replace(/^#\/?/, "").split("?");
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
  if (state.skipNext) { state.skipNext = false; return; }
  if (state.dirty && !confirm("You have unsaved edits to this email. Leave without saving?")) {
    state.skipNext = true; history.back(); return;
  }
  state.dirty = false; state.live = null;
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
    if (!samePage && animateOK()) $$(".ring .n[data-count]", main).forEach((n) => { const v = +n.dataset.count; tween(1100, (k) => { n.textContent = Math.round(v * k); }); });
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
  const ov = document.createElement("div");
  ov.className = "overlay finder-ov";
  ov.innerHTML = `<div class="finder" role="dialog" aria-modal="true" aria-label="Go to a page, company or task">
    <div class="finder-in">${icon("search")}<input id="fq" placeholder="Go to a page, company or task" autocomplete="off" spellcheck="false" aria-label="Search"><kbd>Esc</kbd></div>
    <div class="finder-list" role="listbox" id="fl"><div class="finder-empty">Loading…</div></div>
    <div class="finder-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>Enter</kbd> open</span><span><kbd>Ctrl</kbd><kbd>K</kbd> from anywhere</span></div></div>`;
  document.body.appendChild(ov);
  const input = $("#fq", ov);
  input.focus();
  let sel = 0, shown = [];
  const close = () => { ov.remove(); document.removeEventListener("keydown", onKey, true); };
  ov.addEventListener("mousedown", (e) => { if (e.target === ov) close(); });
  const m = state.meta || {}, ns = nextStep(m);
  const base = [
    { group: "Next step", label: ns.label, sub: ns.why, href: ns.href, ic: "sparkle" },
    ...NAV.map((n) => ({ group: "Pages", label: n[1], href: `#/${n[0]}`, ic: n[2] })),
    ...TOOLS.map((n) => ({ group: "Pages", label: n[1], href: `#/${n[0]}`, ic: n[2] })),
    ...(m.pending_replies ? [{ group: "Tasks", label: "Answer replies", sub: plural(m.pending_replies, "reply") + " waiting", href: "#/approvals?kind=reply", ic: "inbox" }] : []),
    ...(m.awaiting_approval ? [{ group: "Tasks", label: "Review drafts", sub: plural(m.awaiting_approval, "draft") + " waiting", href: "#/approvals", ic: "mailcheck" }] : []),
    { group: "Tasks", label: "Import companies", sub: "Paste websites, upload a CSV or load demo data", href: "#/discovery", ic: "plus" },
    { group: "Tasks", label: "Book a meeting", href: "#/meetings", ic: "calendar" },
    { group: "Tasks", label: "Switch light or dark theme", run: () => $("#theme-toggle")?.click(), ic: "moon" },
  ];
  const render = () => {
    const q = input.value.trim().toLowerCase();
    const companies = (finderCache?.rows || []).map((c) => ({ group: "Companies", label: c.name, sub: `${c.status_label}${c.domain ? ` · ${c.domain}` : ""}`, href: `#/company/${c.id}`, face: c.name, key: c.domain }));
    const all = [...base, ...companies];
    shown = (q ? all.filter((x) => `${x.label} ${x.sub || ""} ${x.key || ""}`.toLowerCase().includes(q)) : [...base.slice(0, 1), ...companies.slice(0, 5), ...base.slice(1)]).slice(0, 14);
    sel = Math.max(0, Math.min(sel, shown.length - 1));
    let g = "";
    $("#fl", ov).innerHTML = shown.map((x, i) => { const h = x.group !== g ? `<div class="finder-group">${x.group}</div>` : ""; g = x.group;
      return `${h}<div class="finder-item ${i === sel ? "on" : ""}" role="option" aria-selected="${i === sel}" data-i="${i}">${x.face ? face({ name: x.face }, "avatar") : `<span class="fi-ic">${icon(x.ic || "arrow")}</span>`}
        <div class="grow"><div class="t">${esc(x.label)}</div>${x.sub ? `<div class="s">${esc(x.sub)}</div>` : ""}</div></div>`; }).join("")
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

setInterval(async () => {
  if (document.visibilityState !== "visible") return;
  const before = state.meta?.active_tasks || 0;
  await refreshMeta();
  if (before > 0 && !(state.meta?.active_tasks)) state.settle = Math.max(state.settle, 1);
  if (state.live && !state.busy && !state.dirty && !$(".overlay") && !$(".menu")) {
    document.body.classList.add("quiet"); // background refresh: content updates without replaying entrance motion
    try { await state.live(); } catch { /* transient */ }
  }
  if (state.settle > 0) state.settle--;
}, 2000);

const page = (head, body, cls = "") => `<div class="page ${cls}">${head}${body}</div>`;
// Page header: big title (with a round back button on detail pages), one line of context, actions on the right.
const head = (title, sub = "", actions = "", crumb = "") => {
  const back = crumb && (crumb.match(/href="([^"]+)"/) || [])[1];
  return `<div class="page-head"><div class="head-row">${back ? (() => { const to = (back.match(/#\/(\w+)/) || [])[1] || "list"; return `<a class="back-btn" href="${back}" aria-label="Back to ${to}" title="Back to ${to}">${icon("back")}</a>`; })() : ""}
    <div><h1>${title}</h1>${sub ? `<p class="sub">${sub}</p>` : ""}</div></div>${actions ? `<div class="actions">${actions}</div>` : ""}</div>`;
};
// Initials bubble with a stable colour per company (stands in for the people avatars in the reference).
const FACE_COLORS = ["#1f8ea8", "#c2621a", "#7a5bd6", "#2f9e6f", "#c23d5a", "#3b6fd1", "#a07a12", "#4b8a99"];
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

// ------------------------------------------------------------------ Overview
async function pageOverview(main) {
  const d = await api("GET", "/api/overview");
  const m = d.metrics;
  if (!m.discovered) {
    const who = ["Agent", "Agent", "Agent", "Agent", "You approve", "Agent sorts it", "You confirm"];
    const what = ["Reads the public website and keeps every source", "Scores it against your ICP rubric", "Finds the right decision-maker",
      "Writes a first email from real signals", "Nothing is sent without you", "Classifies the reply and drafts a response", "A rule-checked 30-minute slot"];
    main.innerHTML = page(head("From a list of websites to booked intro calls", "Give the agent company websites. It does the research and writing; you make every decision that reaches a prospect."),
      `<div class="card welcome"><ol class="welcome-path">${PATH_STAGES.map((st, i) => `<li style="--i:${i}" class="${who[i].startsWith("You") ? "you" : ""}">
          <span class="node"></span><div class="title">${st}</div><div class="who">${who[i]}</div><div class="sub">${what[i]}</div></li>`).join("")}</ol>
        <div class="welcome-foot"><div><b>Start with your own list</b>, or try the whole flow on ten fictional companies first. Demo data is labelled everywhere and never emails anyone.</div>
          <div class="actions"><button class="btn" id="load-demo">${icon("play")}Try with demo companies</button><a class="btn primary" href="#/discovery">${icon("plus")}Import websites</a></div></div></div>`);
    $("#load-demo").onclick = (e) => withBusy(e.currentTarget, async () => {
      const r = await api("POST", "/api/discovery/demo");
      toast(`${r.created.length} demo companies added — research started`); location.hash = "#/discovery";
    });
    return;
  }
  const hours = Math.floor(m.minutes_saved / 60), mins = m.minutes_saved % 60;
  const g = d.groups || { waiting: [], qualified: [], meetings: [] };
  const pctOf = (a, b) => (b ? Math.max(a ? 4 : 0, Math.min(100, (100 * a) / b)) : 0);
  // One list of everything that needs the Growth Lead, replies first; each row opens its detail on the right.
  const items = [
    ...d.pending_drafts.map((x) => ({ key: `d${x.id}`, name: x.company.name, demo: x.company.is_demo, sub: x.subject, tag: KIND_LABEL[x.kind], tone: x.kind === "reply" ? "blue" : "accent",
      company: x.company, draft: x, contact: x.contact, href: `#/approvals?draft=${x.id}`, cta: x.kind === "reply" ? "Review reply" : "Review email" })),
    ...d.attention.map((c) => ({ key: `c${c.id}`, name: c.name, demo: c.is_demo, sub: c.status === "failed" && c.last_error ? c.last_error : c.next_action || c.status_label, tag: c.status_label, tone: STATUS_TONE[c.status] || "",
      company: c, contact: c.contact, href: `#/company/${c.id}`, cta: c.status === "failed" ? "Open and retry" : "Open company" })),
  ];
  const tab = state.ovTab || "needs";
  const sel = items.find((x) => x.key === state.ovSel) || items[0];
  const detail = (it) => {
    if (!it) return "";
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
  main.innerHTML = page(head("Overview", esc(ns.why),
      `<a class="btn icon" href="#/discovery" title="Import companies" aria-label="Import companies">${icon("plus")}</a><a class="btn primary" href="${ns.href}">${esc(ns.label)}</a>`),
    `${journey(m)}
    <div class="summary">
      <section class="card" aria-label="Key numbers"><div class="kpis">
        <div class="kpi"><div class="kpi-top"><span class="k">Waiting on you</span>${m.awaiting_approval ? '<a class="link small" href="#/approvals">Review</a>' : ""}</div>
          <div class="v">${m.awaiting_approval}<small>${m.awaiting_approval === 1 ? "draft" : "drafts"}</small></div>${bar3d(pctOf(m.awaiting_approval, m.qualified), "accent", "kpi-bar", "kpi-waiting")}
          <p class="kpi-note">${m.awaiting_approval ? `Ready to send to ${plural(g.waiting.length, "company")}` : "Nothing waiting. New drafts land here."}</p>${coins(g.waiting, "#/approvals", "No drafts waiting")}</div>
        <div class="kpi data"><div class="kpi-top"><span class="k">Qualified</span><a class="link small" href="#/pipeline?sort=score">View</a></div>
          <div class="v">${m.qualified}<small>of ${m.researched}</small></div>${bar3d(pctOf(m.qualified, m.researched), "data", "kpi-bar", "kpi-qualified")}
          <p class="kpi-note">${m.researched ? `${Math.round((100 * m.qualified) / m.researched)}% of researched companies fit your ICP` : "Import companies to start"}</p>${coins(g.qualified, "#/pipeline?sort=score", "None qualified yet")}</div>
        <div class="kpi win"><div class="kpi-top"><span class="k">Meetings booked</span>${m.meetings ? '<a class="link small" href="#/meetings">See</a>' : ""}</div>
          <div class="v">${m.meetings}<small>${m.meetings === 1 ? "intro call" : "intro calls"}</small></div>${bar3d(pctOf(m.meetings, m.qualified), "green", "kpi-bar", "kpi-meetings")}
          <p class="kpi-note">${m.qualified ? `${m.meetings} of ${m.qualified} qualified companies` : "Meetings appear once prospects reply"}</p>${coins(g.meetings, "#/meetings", "None booked yet")}</div>
      </div>${outreachStrip(m)}<div class="kpi-foot">
        <span title="Estimated from completed agent tasks">Time saved <b>${hours ? `${hours}h ` : ""}${mins}m</b> <span class="faint">est.</span></span><span>Agent success <b>${pct(m.success_rate)}</b></span>
        ${m.failed_tasks ? `<a class="link" href="#/activity?tab=tasks&status=failed">Failed tasks <b style="color:var(--red)">${m.failed_tasks}</b></a>` : ""}</div></section>
      <section class="card feature hud skyline-wrap" aria-label="Pipeline funnel"><div class="feature-head"><div><div class="k">Companies in play</div><div class="v">${m.discovered}</div></div>
          <span class="status-chip"><span class="sdot ${m.active_tasks ? "live" : ""}"></span>${m.active_tasks ? `${m.active_tasks} running` : "Agents idle"}</span></div>
        <div id="skyline"></div>
        <div class="feature-foot"><span class="small faint">Drag to turn it all the way round</span><a class="btn primary pill-cta" href="#/pipeline">Open pipeline</a></div></section>
    </div>
    <section class="card work" aria-label="Your work">
      <div class="work-tabs" role="tablist">
        <button role="tab" data-ovtab="needs" class="${tab === "needs" ? "active" : ""}">Needs you <span class="n">${items.length}</span></button>
        <button role="tab" data-ovtab="activity" class="${tab === "activity" ? "active" : ""}">Agent decisions</button>
      </div>
      <div class="work-head"><h3>${tab === "needs" ? "Waiting for your decision" : "Recent agent decisions"}</h3>${tab === "activity" ? '<a class="link small" href="#/activity">All activity</a>' : ""}</div>
      ${tab === "needs" ? (items.length ? `<div class="work-body"><div class="wlist" role="listbox" aria-label="Items waiting for you">${items.map((it) => `<div class="witem ${it === sel ? "selected" : ""}" role="option" tabindex="0" aria-selected="${it === sel}" data-sel="${it.key}">
            ${face({ name: it.name }, "avatar")}<div style="min-width:0"><div class="title">${esc(it.name)}</div><div class="sub">${esc(it.sub || "")}</div></div><span class="pill ${it.tone}">${esc(it.tag)}</span></div>`).join("")}</div>
          <div id="ov-detail">${detail(sel)}</div></div>`
        : `<div class="work-body single">${empty({ ic: "check", title: "You're all caught up", text: "Nothing is waiting on you. New drafts and replies appear here." })}</div>`)
      : `<div class="work-body single"><div class="timeline">${d.activity.map((e) => eventRow(e)).join("") || empty({ title: "No activity yet" })}</div></div>`}
    </section>`);
  mountSkyline($("#skyline"), d.funnel);
  $$("[data-ovtab]").forEach((b) => b.onclick = () => { state.ovTab = b.dataset.ovtab; pageOverview(main); });
  $$("[data-sel]").forEach((el) => {
    const pickIt = () => { state.ovSel = el.dataset.sel; $$(".witem").forEach((x) => { x.classList.toggle("selected", x === el); x.setAttribute("aria-selected", x === el); }); $("#ov-detail").innerHTML = detail(items.find((x) => x.key === el.dataset.sel)); };
    el.onclick = pickIt; el.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pickIt(); } };
  });
  state.live = async () => { if (agentsBusy()) await pageOverview(main); };
}

// The path from a list of websites to a booked meeting, with the one next step highlighted.
// Hidden once the first meeting is confirmed.
function journey(m) {
  if (m.meetings > 0) return "";
  const steps = [
    { done: m.discovered > 0, title: "Import companies", text: `${m.discovered} added`, href: "#/discovery", cta: "Import" },
    { done: m.researched > 0 && !m.active_tasks, title: "Agent researches & drafts", text: m.active_tasks ? `${m.active_tasks} task(s) running…` : `${m.qualified} qualified of ${m.researched}`, href: "#/pipeline", cta: "Pipeline" },
    { done: m.sent > 0, title: "Review & send", text: m.awaiting_approval ? `${m.awaiting_approval} waiting for you` : m.sent ? `${m.sent} sent` : "Nothing to review yet", href: "#/approvals", cta: "Review drafts" },
    { done: m.replies > 0 && !m.pending_replies, title: "Handle replies", text: m.pending_replies ? `${m.pending_replies} response${m.pending_replies === 1 ? "" : "s"} to approve` : m.replies ? `${m.replies} received` : state.meta?.demo_companies ? "Use “Simulate reply” in the inbox" : "Waiting for prospects", href: m.pending_replies ? "#/approvals" : "#/inbox", cta: m.pending_replies ? "Review response" : "Open inbox" },
    { done: false, title: "Book the meeting", text: "Confirm a rule-compliant slot", href: "#/meetings", cta: "Meetings" },
  ];
  const current = steps.findIndex((s) => !s.done);
  const fill = (current / (steps.length - 1)) * 100;
  return `<section class="card journey" aria-label="Your path to the first meeting"><div class="journey-head"><h3>Your path to the first meeting</h3><span class="meta">Step ${current + 1} of ${steps.length}</span></div>
    <div class="journey-steps" style="--fill:${fill}%"><div class="path-track"><span class="path-fill anim"></span></div><ol>${steps.map((s, i) => `<li class="${s.done ? "done" : i === current ? "current" : ""}" style="--i:${i}">
    <span class="dot">${s.done ? icon("check", "sm") : i + 1}</span><div class="title">${s.title}</div><div class="sub">${esc(s.text)}</div>
    ${i === current ? `<a class="btn sm primary" href="${s.href}">${s.cta}</a>` : ""}</li>`).join("")}</ol></div></section>`;
}

// ------------------------------------------------------------------ Discovery
async function pageDiscovery(main, r) {
  const tab = r.query.tab || "find";
  main.innerHTML = page(head("Discovery", "Add the companies you want researched. The agent normalises and de-duplicates the list, then researches each company in the background."),
    `<div class="grid-2">
      <div class="stack">
        <div class="card"><div class="card-head"><div class="seg" role="tablist">
          ${[["find", "Find companies"], ["paste", "Paste websites"], ["csv", "Upload CSV"], ["news", "News sources"], ["demo", "Demo data"]].map(([k, l]) => `<button role="tab" class="${tab === k ? "active" : ""}" data-tab="${k}">${l}</button>`).join("")}
        </div></div><div class="card-body" id="disc-body"></div></div>
        <div id="import-result"></div>
      </div>
      <div class="card"><div class="card-head"><h3>Runs</h3><span class="meta">Live progress</span></div><div id="runs">${skeleton(3)}</div></div>
    </div>`);
  $$("[data-tab]").forEach((b) => b.onclick = () => { location.hash = `#/discovery?tab=${b.dataset.tab}`; });
  const body = $("#disc-body");
  const showResult = (res) => {
    const lines = [...res.duplicates.map((d) => `<li><span class="mono">${esc(d.value)}</span> — ${esc(d.reason)}${d.company_id ? ` · <a class="link" href="#/company/${d.company_id}">open</a>` : ""}</li>`),
      ...res.invalid.map((d) => `<li><span class="mono">${esc(d.value || "(empty)")}</span> — ${esc(d.reason)}</li>`)];
    $("#import-result").innerHTML = `<div class="notice ${res.created.length ? "ok" : "warn"}">${icon(res.created.length ? "check" : "info")}<div>
      <b>${plural(res.created.length, "company")} added</b>${res.created.length ? " — research has started" : ""}. ${res.duplicates.length} duplicate, ${res.invalid.length} invalid.
      ${lines.length ? `<ul style="margin:6px 0 0;padding-left:18px">${lines.join("")}</ul>` : ""}</div></div>`;
    loadRuns();
  };
  if (tab === "find") {
    // Find companies: the rubric decides what to look for; funding news supplies names; the pipeline scores them.
    const plan = await api("GET", "/api/discovery/find/plan");
    let runId = state.finderRun || (await api("GET", "/api/discovery/find/latest"))?.run_id || null;
    const stageText = plan.stages.length ? plan.stages.join(", ") : "any stage";
    body.innerHTML = `<div class="find-plan">
        <p class="muted" style="margin-bottom:12px">Finds companies that just raised money, then scores each one against <b>your ICP rubric</b> and keeps the best.</p>
        <div class="find-rubric"><div class="fr-h">Your rubric <a class="link small" href="#/settings">Change</a></div>
          <div class="row wrap" style="gap:6px">${plan.criteria.map((c) => `<span class="chip">${esc(c.label)} <span class="faint">${c.weight}${c.required ? ", required" : ""}</span></span>`).join("")}</div>
          <div class="small faint" style="margin-top:8px">Qualifies at ${plan.threshold}+ · looking for ${esc(stageText)}</div></div>
        <div class="find-sources">${plan.sources.map((x) => `<div class="fs ${x.status}"><span class="fs-dot"></span><div><b>${esc(x.label)}</b><div class="small faint">${esc(x.note)}</div></div></div>`).join("")}</div>
        <div class="row wrap" style="gap:10px;margin-top:16px;align-items:end">
          <div class="field" style="width:150px"><label for="fl">How many to keep</label><select id="fl" class="select">${[5, 10, 15, 20].map((n) => `<option value="${n}" ${n === 10 ? "selected" : ""}>Best ${n}</option>`).join("")}</select></div>
          <button class="btn primary" id="find-go">${icon("search")}Find companies</button></div>
        <p class="hint" style="margin-top:8px">Takes about a minute. Nothing is emailed: you review every company before any draft is sent.</p></div>`;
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
          <div class="small faint" style="margin-top:4px">It keeps searching new feeds and industries until it has ${target} companies that match your rubric. Emails are looked up only for the final ${target}.</div>`
        : sm.error ? `<div class="notice error">${icon("alert")}<div><b>The search stopped.</b> ${esc(sm.error)}</div></div>`
        : sm.reached || found >= target ? `<b>Found ${Math.min(found, target)} of ${target} companies that match your rubric</b> <span class="muted">in ${sm.rounds || 1} ${(sm.rounds || 1) === 1 ? "round" : "rounds"}. Emails were looked up for the top ${sm.shortlisted ?? target} only${sm.shortlisted && found > sm.shortlisted ? `; ${found - sm.shortlisted} more qualified companies have a Find contact button.` : "."}</span>`
        : `<b>Found ${found} of ${target} after ${sm.rounds || 1} rounds.</b> <span class="muted">The feeds have no more matching companies right now. Run it again later for fresh headlines, or loosen the rubric in Settings.</span>`;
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
      const strip = sm.headlines || running ? `<ol class="search-strip" aria-label="Search progress">${steps.map(([l, n, of], i) => `<li class="${i === nowAt ? "now" : i < nowAt || !running ? "done" : ""}">
          <b data-cnt="fs-${runId}-${i}">${n}</b>${of ? `<small>${of}</small>` : ""}<span>${l}</span>${i === nowAt ? '<i class="fill-pending" aria-hidden="true"></i>' : ""}</li>`).join("")}</ol>` : "";
      el.innerHTML = `<div class="card find-result"><div class="card-body">${head}${strip}
        ${sm.headlines ? `<div class="small faint" style="margin-top:8px">Read ${sm.headlines} funding headlines · matched ${sm.resolved ?? 0} to real websites${sk.outside_stage ? ` · ${sk.outside_stage} outside your funding stage` : ""}${sk.already_known ? ` · ${sk.already_known} already in your pipeline` : ""}${sk.unresolved ? ` · ${sk.unresolved} websites couldn't be verified` : ""}</div>` : ""}</div>
        ${best.length ? `<div class="find-h">Best matches <span class="faint">${best.length}</span></div><div class="wlist" style="padding:0 8px 8px">${best.map(row).join("")}</div>` : ""}
        ${others.length ? `<details class="find-others"${best.length ? "" : " open"}><summary>${best.length ? "Other companies checked" : "Companies checked"} <span class="faint">${others.length}</span></summary><div class="wlist" style="padding:0 8px 8px">${others.map(row).join("")}</div></details>` : ""}
        ${!running && f.companies.length ? `<div class="card-body" style="border-top:1px solid var(--border)"><span class="small faint">Check each website is the right company: names can be shared. The headline under each name shows where it came from.</span></div>` : ""}</div>`;
      state.finderRunning = running;
      clearTimeout(state.finderTimer);
      if (running) state.finderTimer = setTimeout(() => { if (location.hash.startsWith("#/discovery") && $("#import-result")) showFind(); }, 1000);
    };
    $("#find-go").onclick = (e) => withBusy(e.currentTarget, async () => {
      const res = await api("POST", "/api/discovery/find", { limit: +$("#fl").value });
      runId = state.finderRun = res.run_id; toast("Searching funding news. You can leave this page; the search keeps running."); await showFind(); loadRuns();
    });
    await showFind();
    const baseLive = () => { loadRuns(); };
    state.live = async () => { if (state.finderRunning || agentsBusy()) { await showFind(); baseLive(); } };
  } else if (tab === "paste") {
    body.innerHTML = `<div class="field"><label for="urls">Company websites</label>
      <textarea id="urls" class="textarea" rows="8" placeholder="acme.com&#10;https://www.example.io&#10;northwind.co"></textarea>
      <span class="hint">One per line or comma-separated. URLs are normalised to their domain; duplicates and invalid entries are reported, not imported.</span></div>
      <div class="row" style="margin-top:14px"><button class="btn primary" id="go">${icon("play")}Start research</button></div>`;
    $("#go").onclick = (e) => withBusy(e.currentTarget, async () => {
      const text = $("#urls").value.trim();
      if (!text) { $("#urls").classList.add("invalid"); throw new Error("Enter at least one company website"); }
      const res = await api("POST", "/api/discovery/import", { text });
      $("#urls").value = ""; showResult(res);
    });
    $("#urls").oninput = (e) => e.target.classList.remove("invalid");
  } else if (tab === "csv") {
    body.innerHTML = `<label class="field" for="csv" style="cursor:pointer"><span class="label">CSV file</span>
      <div class="notice" style="justify-content:center;padding:28px;border-style:dashed">${icon("upload")}<div><b id="csv-name">Choose a .csv file</b><div class="hint">Needs a <span class="mono">website</span>, <span class="mono">url</span> or <span class="mono">domain</span> column (optional <span class="mono">name</span>), or one URL per line.</div></div></div>
      <input id="csv" type="file" accept=".csv,text/csv" class="hide"></label>
      <div class="row" style="margin-top:14px"><button class="btn primary" id="go" disabled>${icon("upload")}Upload and research</button></div>`;
    $("#csv").onchange = (e) => { $("#csv-name").textContent = e.target.files[0]?.name || "Choose a .csv file"; $("#go").disabled = !e.target.files.length; };
    $("#go").onclick = (e) => withBusy(e.currentTarget, async () => {
      const fd = new FormData(); fd.append("file", $("#csv").files[0]);
      showResult(await api("POST", "/api/discovery/csv", fd));
    });
  } else if (tab === "news") {
    const feeds = await api("GET", "/api/discovery/feeds");
    body.innerHTML = `<div class="form-row"><div class="field"><label for="feed">Source</label><select id="feed" class="select">${feeds.map((f) => `<option value="${f.key}" data-q="${esc(f.default_query || "")}">${esc(f.label)}</option>`).join("")}</select></div>
      <div class="field" id="q-field"><label for="q">Search query</label><input id="q" class="input" value="${esc(feeds[0].default_query || "")}"></div></div>
      <div class="row" style="margin-top:14px"><button class="btn primary" id="go">${icon("refresh")}Fetch headlines</button><span class="hint">Live RSS. Headlines become candidates; you confirm each domain before research starts.</span></div>
      <div class="section-title">Candidates</div><div id="cands"></div>`;
    const syncQ = () => { const opt = $("#feed").selectedOptions[0]; $("#q-field").classList.toggle("hide", !opt.dataset.q); };
    $("#feed").onchange = syncQ; syncQ();
    const loadCands = async () => {
      const cands = await api("GET", "/api/discovery/candidates");
      $("#cands").innerHTML = cands.length ? `<div class="card"><div class="list">${cands.map((c) => `<div class="list-item"><div class="grow">
        <div class="title">${esc(c.name || "Unknown company")}</div><div class="sub"><a class="link" href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.headline)} ${icon("external", "sm")}</a></div>
        <div class="row" style="margin-top:8px"><input class="input" style="max-width:220px;height:30px" placeholder="company domain" data-domain="${c.id}"><button class="btn sm" data-add="${c.id}">Add</button><button class="btn sm ghost" data-dismiss="${c.id}">Dismiss</button></div>
        </div><span class="faint small nowrap">${esc(c.source)}</span></div>`).join("")}</div></div>` : `<p class="hint">No candidates yet. Fetch a source above.</p>`;
      $$("[data-add]").forEach((b) => b.onclick = () => withBusy(b, async () => {
        const domain = $(`[data-domain="${b.dataset.add}"]`).value.trim();
        if (!domain) throw new Error("Enter the company's domain first");
        showResult(await api("POST", `/api/discovery/candidates/${b.dataset.add}/add`, { domain })); loadCands();
      }));
      $$("[data-dismiss]").forEach((b) => b.onclick = () => withBusy(b, async () => {
        const cid = b.dataset.dismiss;
        await api("POST", `/api/discovery/candidates/${cid}/dismiss`); loadCands();
        toast("Headline dismissed", "ok", { label: "Undo", undo: async () => { await api("POST", `/api/discovery/candidates/${cid}/restore`); toast("Headline restored"); loadCands(); } });
      }));
    };
    $("#go").onclick = (e) => withBusy(e.currentTarget, async () => {
      const res = await api("POST", "/api/discovery/feeds", { feed: $("#feed").value, query: $("#q").value });
      toast(`${res.items} headlines read, ${res.new_candidates} new candidates`); loadCands();
    });
    loadCands();
  } else {
    body.innerHTML = `<p class="muted">Loads ten <b>fictional</b> SaaS companies on reserved <span class="mono">.example</span> domains. They run through the same agents as real companies — research, qualification, contacts and drafting — but their web pages, contacts, sends and calendar are simulated and labelled <span class="tag demo">Demo</span> everywhere.</p>
      <div class="row" style="margin-top:14px"><button class="btn primary" id="go">${icon("play")}Load demo companies</button></div>`;
    $("#go").onclick = (e) => withBusy(e.currentTarget, async () => showResult(await api("POST", "/api/discovery/demo")));
  }

  async function loadRuns() {
    const runs = (await api("GET", "/api/runs?limit=30")).filter((x) => x.kind === "discovery").slice(0, 12);
    const el = $("#runs"); if (!el) return;
    el.innerHTML = runs.length ? `<div class="list">${runs.map((run, idx) => {
      const running = run.status === "running";
      const tone = { running: "blue live", completed: "green", completed_with_errors: "amber", cancelled: "" }[run.status] || "";
      // Only the newest (or a running) run is open; older runs fold to one line so the column stays readable.
      if (idx > 0 && !running) {
        return `<details class="list-item run-old"><summary><span class="ro-id">Run #${run.id}</span><span class="pill ${tone}">${esc(run.status.replace(/_/g, " "))}</span>
          <span class="ro-meta">${plural(run.companies.length, "company")} · ${relTime(run.created_at)}</span>${icon("chevron", "sm")}</summary>
          <div class="ro-body">${run.companies.length ? runOutcome(run.companies) : ""}<div class="list">${run.companies.map((c) => `<a class="list-item click" href="#/company/${c.id}">${face({ name: c.name }, "face")}<span class="grow truncate">${esc(c.name)}</span>${statusPill(c.status, c.status_label)}</a>`).join("")}</div></div></details>`;
      }
      return `<div class="list-item" style="display:block"><div class="row between" style="align-items:flex-start"><div class="grow"><div class="title">Run #${run.id} <span class="pill ${tone}" style="margin-left:4px">${esc(run.status.replace(/_/g, " "))}</span></div>
        <div class="faint small">${esc(run.kind === "discovery" ? "Import" : "Pipeline")} · ${esc(run.source)} · ${relTime(run.created_at)}</div></div>
        ${running ? `<button class="btn sm danger" data-cancel="${run.id}">${icon("stop", "sm")}Cancel</button>` : ""}</div>
        ${run.total ? `<div class="row" style="margin-top:8px"><div class="progress grow ${running ? "live" : ""}"><span style="width:${run.progress * 100}%"></span></div><span class="small faint nowrap">${run.done}/${run.total} tasks${run.tasks.failed ? ` · ${run.tasks.failed} failed` : ""}</span></div>` : ""}
        ${!running && run.companies.length ? runOutcome(run.companies) : ""}
        ${run.companies.length ? (running ? `<div class="row wrap" style="margin-top:8px;gap:6px">${run.companies.slice(0, 6).map((c) => `<a class="chip btnlike" href="#/company/${c.id}">${esc(c.name)} · ${esc(c.status_label)}</a>`).join("")}${run.companies.length > 6 ? `<span class="chip">+${run.companies.length - 6}</span>` : ""}</div>`
          : `<details class="run-list"><summary>Show ${plural(run.companies.length, "company")}</summary><div class="list">${run.companies.map((c) => `<a class="list-item click" href="#/company/${c.id}">${face({ name: c.name }, "face")}<span class="grow truncate">${esc(c.name)}</span>${statusPill(c.status, c.status_label)}</a>`).join("")}</div></details>`) : ""}
      </div>`;
    }).join("")}</div>` : empty({ ic: "play", title: "No runs yet", text: "Each import starts a run you can monitor and cancel here." });
    $$("[data-cancel]").forEach((b) => b.onclick = () => withBusy(b, async () => {
      const res = await api("POST", `/api/runs/${b.dataset.cancel}/cancel`); toast(`Run cancelled — ${res.cancelled_tasks} queued task(s) stopped`); loadRuns();
    }));
    return runs;
  }
  await loadRuns();
  if (tab !== "find") state.live = async () => { if (agentsBusy()) await loadRuns(); };
}

// What a finished run produced, and the one obvious next step.
function runOutcome(companies) {
  const n = (set) => companies.filter((c) => set.includes(c.status)).length;
  const ready = n(["awaiting_approval", "approved"]);
  const notFit = n(["disqualified"]);
  const attention = n(["needs_review", "contact_missing", "failed", "cancelled"]);
  const later = companies.length - ready - notFit - attention;
  const parts = [ready && `<b>${ready}</b> ${ready === 1 ? "draft" : "drafts"} ready`, notFit && `${notFit} not a fit`,
    attention && `<a class="link" href="#/pipeline?status=needs_review,contact_missing,failed,rejected,cancelled">${attention} need${attention === 1 ? "s" : ""} you</a>`,
    later > 0 && `${later} further along`].filter(Boolean);
  return `<div class="run-outcome"><span class="small">${parts.join(" · ")}</span>
    ${ready ? `<a class="btn sm primary" href="#/approvals">Review drafts ${icon("arrow", "sm")}</a>` : ""}</div>`;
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
      <span class="count-note" id="count"></span></div>
    <div class="stage-bar" id="stage-bar" role="group" aria-label="Companies by stage"></div>
    <section class="card work"><div class="work-tabs" role="tablist" id="stage-tabs"></div>
      <div class="work-head"><h3 id="tab-title">All companies</h3></div><div id="triage"></div><div class="table-wrap pipe-scroll" id="table" style="padding:0 8px 8px">${skeleton(6)}</div></section>`);
  const load = async () => {
    const params = new URLSearchParams({ sort: q.sort }); if (q.q) params.set("q", q.q);
    const all = await api("GET", `/api/companies?${params}`);
    const inGroup = (c, v) => !v || v.split(",").includes(c.status);
    const rows = all.filter((c) => inGroup(c, q.status));
    $("#stage-tabs").innerHTML = STATUS_FILTERS.map(([v, l]) => { const n = all.filter((c) => inGroup(c, v)).length;
      return `<button role="tab" data-st="${v}" class="${q.status === v ? "active" : ""}" aria-selected="${q.status === v}">${l} <span class="n">${n}</span></button>`; }).join("");
    // how the whole pipeline splits across stages; each segment filters to that stage
    const TONES = ["var(--accent)", "var(--blue, #3653d1)", "var(--green)", "var(--green)", "var(--amber)", "var(--text-3)"];
    const groups = STATUS_FILTERS.slice(1).map(([v, l], i) => ({ v, l, n: all.filter((c) => inGroup(c, v)).length, c: TONES[i] })).filter((g) => g.n);
    $("#stage-bar").innerHTML = all.length ? groups.map((g) => `<button class="sb-seg ${q.status === g.v ? "on" : ""}" style="flex:${g.n};--c:${g.c}" data-st="${g.v}" title="${g.l}: ${g.n}" aria-label="${g.l}: ${g.n} companies">
        <span class="sb-n">${g.n}</span><span class="sb-l">${g.l}</span></button>`).join("") : "";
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
    $$("[data-st]").forEach((b) => b.onclick = () => { q.status = q.status === b.dataset.st && b.classList.contains("sb-seg") ? "" : b.dataset.st; sync(); });
    $("#tab-title").textContent = q.status ? STATUS_FILTERS.find(([v]) => v === q.status)?.[1] || "Companies" : "All companies";
    $("#count").textContent = plural(rows.length, "company");
    $("#table").innerHTML = rows.length ? `<table class="table"><thead><tr>
      <th class="sortable" data-sort="name">Company</th><th class="sortable" data-sort="status">Stage · next action</th><th class="sortable" data-sort="score">ICP score</th><th class="col-opt">Funding</th><th>Decision-maker</th><th class="sortable" data-sort="recent">Last activity</th></tr></thead><tbody>
      ${rows.map((c) => `<tr class="click" data-id="${c.id}" tabindex="0">
        <td><div class="primary-cell co-name">${esc(c.name)} ${demoTag(c)}</div><div class="sub-cell">${esc(c.domain)}</div></td>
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
  let t; $("#q").oninput = (e) => { clearTimeout(t); t = setTimeout(() => { q.q = e.target.value.trim(); sync(); }, 220); };
  $("#sort").onchange = (e) => { q.sort = e.target.value; sync(); };
  await load();
  state.live = async () => { if (agentsBusy() && document.activeElement?.id !== "q") await load(); };
}

// ------------------------------------------------------------------ Company workspace
const CAT_LABEL = { saas: "SaaS model", b2b: "B2B", consumer: "Consumer", services: "Services", funding: "Funding", enterprise: "Enterprise", compliance: "Compliance", audit_prep: "Audit in progress", security_review: "Security reviews", hiring: "Security hiring", hiring_sales: "Enterprise sales hiring", expansion: "Expansion", mature_compliance: "Mature GRC", product: "Product", inference: "Inference" };
const pageShort = (u) => { try { const p = new URL(u).pathname.replace(/\/$/, ""); return p ? p.split("/").pop() : "home"; } catch { return ""; } };
const pagePath = (u) => { try { const x = new URL(u); return x.host + (x.pathname === "/" ? "" : x.pathname); } catch { return u || ""; } };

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
  if (c.status === "needs_review" || c.status === "disqualified") actions.push(`<button class="btn ${c.status === "needs_review" ? "primary" : ""}" data-act="qualify">Qualify anyway</button>`);
  if (c.status === "needs_review") actions.push(`<button class="btn" data-act="disqualify">Disqualify</button>`);
  if (c.status === "qualified") actions.push(`<button class="btn primary" data-act="find-contact">${icon("search")}Find contact</button>`);
  if (c.status === "contact_missing") actions.push(`<button class="btn primary" data-act="add-contact">${icon("plus")}Add contact</button>`);
  if (pendingDraft) actions.push(`<a class="btn primary" href="#/approvals?draft=${pendingDraft.id}">${icon("mailcheck")}${pendingDraft.status === "approved" ? "Send approved email" : pendingDraft.kind === "reply" ? "Review reply" : pendingDraft.kind === "follow_up" ? "Review follow-up" : "Review email"}</a>`);
  if (["sent", "follow_up_due", "nurture"].includes(c.status) && !pendingDraft) actions.push(`<button class="btn" data-act="follow-up">Draft follow-up</button>`);
  if (post) actions.push(`<button class="btn" data-act="reply">${icon("inbox")}Simulate reply</button>`);
  actions.push(`<button class="btn icon" data-act="more" aria-label="More actions">${icon("dots")}</button>`);
  // The page's one main action lives in the stage panel, next to the step it completes; the header keeps the rest.
  const pi = actions.findIndex((a) => a.includes("btn primary"));
  let mainAction = pi >= 0 ? actions.splice(pi, 1)[0] : "";
  if (!mainAction && c.status === "meeting_booked") mainAction = `<a class="btn primary" href="#/meetings">${icon("calendar")}See the meeting</a>`;
  if (!mainAction && ["sent", "follow_up_due", "nurture", "replied"].includes(c.status)) mainAction = `<a class="btn primary" href="#/inbox?c=${c.id}">${icon("inbox")}Open conversation</a>`;

  const tabs = [["overview", "Overview"], ["evidence", `Evidence <span class="count">${d.evidence.length}</span>`], ["outreach", `Outreach <span class="count">${d.messages.length + d.drafts.length}</span>`], ["activity", "Activity"]];
  main.innerHTML = page(head(`${esc(c.name)} <span style="vertical-align:middle">${demoTag(c)}</span>`,
    `<a class="link" href="${esc(c.website)}" target="_blank" rel="noopener">${esc(c.domain)} ${icon("external", "sm")}</a>${c.product ? ` · ${esc(c.product)}` : ""}`,
    actions.join(""), `<a href="${esc(state.cameFrom || "#/pipeline")}">Back</a> / <span>${esc(c.name)}</span>`),
    `<div class="card deal-card hud"><div class="deal-grid"><div class="deal-visual" id="stairs3d"></div>
      <div class="deal-info"><div class="row wrap" style="gap:8px">${statusPill(c.status, c.status_label)}
          ${working ? '<span class="small faint row"><span class="spinner" style="width:12px;height:12px"></span>Agent working</span>' : ""}</div>
        <div class="deal-stage">Stage ${pathState(c).i + 1} of ${PATH_STAGES.length} <span>${PATH_STAGES[pathState(c).i]}</span></div>
        <p class="deal-note">${esc(pathState(c).note)}</p>
        ${c.next_action && !/^(wait|none)/i.test(c.next_action) && c.next_action !== pathState(c).note ? `<p class="deal-next">Next: ${esc(c.next_action)}</p>` : ""}
        ${mainAction ? `<div class="deal-cta">${mainAction}</div>` : ""}</div>
      ${whatNext(c, primary)}
      ${q ? (() => { const thr = +((q.rationale || "").match(/(\d+) threshold/) || [])[1] || +state.meta?.icp_threshold || 65, g = Math.round(q.score) - thr;
        return `<div class="deal-score">${ring(q.score, "ICP score", "", thr)}<div class="ring-verdict ${q.decision}">${esc({ qualified: "Qualified", disqualified: "Not a fit", needs_review: "Needs review" }[q.decision] || "")}</div>
          <div class="small faint">${g >= 0 ? `${g ? `${g} above` : "Right on"} the ${thr} needed` : `${-g} short of ${thr}`}</div></div>`; })() : ""}</div></div>
     ${c.status === "failed" && c.last_error ? `<div class="notice error" style="margin-bottom:16px">${icon("alert")}<div><b>${esc(agentLabel(c.failed_stage))} failed:</b> ${esc(c.last_error)}</div></div>` : ""}
     ${c.opted_out ? `<div class="notice warn" style="margin-bottom:16px">${icon("shield")}<div>This prospect opted out. Sending, follow-ups and scheduling are blocked.</div></div>` : ""}
     <div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" class="${tab === k ? "active" : ""}" data-tab="${k}">${l}</button>`).join("")}</div>
     <div id="tab-body"></div>`);
  mountStairs($("#stairs3d"), c);
  $$("[data-tab]").forEach((b) => b.onclick = () => history.replaceState(null, "", `#/company/${c.id}?tab=${b.dataset.tab}`) || pageCompany(main, { ...r, query: { tab: b.dataset.tab } }));
  const tb = $("#tab-body");

  if (tab === "overview") {
    const crit = q?.criteria || [];
    tb.innerHTML = `<div class="grid-2"><div class="stack">
      <div class="card"><div class="card-head"><h3>ICP qualification</h3>${q ? `<span class="row">${engineTag(q.engine)}<span class="meta">${relTime(q.created_at)}</span></span>` : ""}</div>
        ${q ? `<div class="card-body"><div class="qual-sum">${statusPill(q.decision === "qualified" ? "sent" : q.decision === "needs_review" ? "needs_review" : "disqualified", { qualified: "Qualified", disqualified: "Not a fit", needs_review: "Needs review" }[q.decision])}
            <span><b>${Math.round(q.score)}</b>/100</span><span class="faint">${pct(q.confidence)} confidence</span>${q.overridden ? '<span class="tag">Overridden</span>' : ""}</div>
          <p class="muted qual-why">${esc(q.rationale)}</p>
          <div class="criteria">${crit.map((cr) => {
            // one row per criterion; its sources fold away (duplicates removed) so the card reads as a checklist
            const seen = new Set(), ev = (cr.evidence_ids || []).map((id) => evById[id]).filter((e) => e && !seen.has(e.claim + e.source_url) && seen.add(e.claim + e.source_url));
            return `<details class="crit"><summary><span class="crit-name">${esc(cr.label)}<span class="faint small"> ${cr.weight} pts${cr.required ? ", required" : ""}</span></span>${verdictPill(cr.status)}</summary>
              ${cr.note ? `<div class="note">${esc(cr.note)}</div>` : ""}
              ${ev.length ? `<div class="ev">${ev.map((e) => `<button class="chip btnlike" data-ev="${e.id}" title="${esc(e.snippet || e.claim)}">${esc(e.claim.slice(0, 44))} <span class="faint">· ${esc(pageShort(e.source_url))}</span></button>`).join("")}</div>` : ""}</details>`; }).join("")}</div>
          ${q.missing?.length ? `<div class="notice" style="margin-top:12px">${icon("info")}<div><b>Missing information:</b> ${esc(q.missing.join(", "))}. Absence on the website is treated as unknown, not as a fail.</div></div>` : ""}
        </div>` : `<div class="card-body">${working ? '<div class="skeleton sk-line"></div><div class="skeleton sk-line" style="width:70%"></div><p class="hint">Research and qualification in progress…</p>' : '<p class="muted">Not qualified yet.</p>'}</div>`}
      </div></div>
      <div class="stack">
        <div class="card"><div class="card-head"><h3>Record</h3><button class="btn sm ghost" data-act="crm" title="Sync the record to your CRM">${icon("refresh", "sm")}Sync</button></div><div class="card-body"><dl class="kv">
          <dt>Business</dt><dd>${esc(c.business_model || "—")} · ${c.is_saas == null ? "SaaS unknown" : c.is_saas ? "SaaS" : "Not SaaS"} · ${c.is_b2b == null ? "B2B unknown" : c.is_b2b ? "B2B" : "Not B2B"}</dd>
          <dt>Funding</dt><dd>${esc(c.funding_stage || "Not found")}</dd>
          <dt>Emails sent</dt><dd>${d.crm_record.emails_sent}${d.crm_record.last_reply ? ` · last reply ${classPill(d.crm_record.last_reply.classification)}` : ""}</dd>
          <dt>Meeting</dt><dd>${d.crm_record.meeting ? `${fmtIST(d.crm_record.meeting.start_utc)} · ${esc(MEETING_LABEL[d.crm_record.meeting.status] || d.crm_record.meeting.status)}` : "—"}</dd>
          ${d.crm_record.follow_up_due ? `<dt>Follow-up</dt><dd>${fmtDateTime(d.crm_record.follow_up_due)}</dd>` : ""}
          <dt>Source</dt><dd>${esc(c.source_detail || c.source)} · added ${fmtDateTime(c.created_at)}</dd></dl>
          <p class="hint" style="margin-top:10px">${d.crm.length ? `CRM last synced ${relTime(d.crm[0].created_at)}: ${[...new Set(d.crm.slice(0, 3).map((x) => `${x.target === "local" ? "local database only" : x.target} (${x.status})`))].join(", ")}` : "Not synced to a CRM yet"}</p></div></div>
        <div class="card"><div class="card-head"><h3>Decision-maker</h3><button class="btn sm" data-act="add-contact">${icon("plus", "sm")}Add</button></div>
          ${primary ? `<div class="card-body"><div class="row between"><div><div style="font-weight:600">${esc(primary.name)}</div><div class="muted small">${esc(primary.title)}</div></div>${emailStatus(primary.email_status)}</div>
            <dl class="kv" style="margin-top:12px"><dt>Email</dt><dd class="mono">${esc(primary.email)}</dd>
            <dt>Profile</dt><dd>${primary.profile_url ? `<a class="link" href="${esc(primary.profile_url)}" target="_blank" rel="noopener">${esc(pagePath(primary.profile_url))}</a>` : "—"}</dd>
            <dt>Source</dt><dd>${esc(primary.source)} · ${pct(primary.confidence)} confidence</dd></dl>
            <p class="muted small" style="margin-top:10px">${esc(primary.rationale || "")}</p></div>
            ${d.contacts.length > 1 ? `<div class="list" style="border-top:1px solid var(--border)">${d.contacts.filter((x) => !x.is_primary).map((x) => `<div class="list-item"><div class="grow"><div class="title">${esc(x.name)}</div><div class="sub">${esc(x.title)} · ${esc(x.email)}</div></div>${emailStatus(x.email_status)}${post ? "" : `<button class="btn sm" data-primary="${x.id}">Make primary</button>`}</div>`).join("")}</div>` : ""}`
            : `<div class="card-body"><p class="muted">${c.status === "contact_missing" ? (state.meta?.hunter_live ? "Hunter.io has nobody with a usable email here at any level we search: compliance, security, engineering, CTO or CEO. Add the right person with Add." : "No contact found. Add one with Add, or connect Hunter.io in Integrations to search automatically.") : "Not searched yet."}</p></div>`}
        </div>
      </div></div>`;
  } else if (tab === "evidence") {
    const filter = r.query.ev || "all";
    const list = filter === "facts" ? facts : filter === "inferences" ? infs : d.evidence;
    tb.innerHTML = `<div class="row between" style="margin-bottom:12px"><div class="seg">${[["all", `All ${d.evidence.length}`], ["facts", `Facts ${facts.length}`], ["inferences", `Inferences ${infs.length}`]].map(([k, l]) => `<button class="${filter === k ? "active" : ""}" data-evf="${k}">${l}</button>`).join("")}</div>
      <span class="hint">Facts quote the company's own pages. Inferences are the agent's interpretation and cite the facts they rest on.</span></div>
      <div class="ev-grid">${list.map((e) => `<article class="ev-card ${e.kind}" id="ev-${e.id}">
        <header class="ev-src"><span class="tag ${e.kind}">${e.kind}</span><span class="ev-cat">${esc(CAT_LABEL[e.category] || e.category)}</span>
          ${e.source_url ? `<a class="ev-page" href="${esc(e.source_url)}" target="_blank" rel="noopener" title="${esc(e.source_url)}">${icon("external", "sm")}${esc(pagePath(e.source_url))}</a>` : ""}</header>
        <b class="ev-claim">${esc(e.claim)}</b>
        ${e.snippet ? `<blockquote>“${esc(e.snippet)}”</blockquote>` : ""}
        <footer class="ev-foot"><span class="ev-conf" title="Confidence ${pct(e.confidence)}"><i style="width:${Math.round((e.confidence || 0) * 100)}%"></i></span><span>${pct(e.confidence)} sure</span>
          ${e.origin === "demo" ? '<span class="tag demo">Demo page</span>' : ""}<span class="faint">${fmtDateTime(e.observed_at)}</span>
          ${e.basis?.length ? `<span>Based on ${e.basis.map((b) => `<button class="chip btnlike" data-ev="${b}">#${b}</button>`).join(" ")}</span>` : ""}</footer></article>`).join("") || `<div class="card">${empty({ title: "No evidence yet", text: working ? "Research is in progress." : "Research has not produced evidence for this company." })}</div>`}</div>`;
    $$("[data-evf]").forEach((b) => b.onclick = () => { history.replaceState(null, "", `#/company/${c.id}?tab=evidence&ev=${b.dataset.evf}`); pageCompany(main, { ...r, query: { tab: "evidence", ev: b.dataset.evf } }); });
  } else if (tab === "outreach") {
    tb.innerHTML = `<div class="grid-2"><div class="stack">
      <div class="card"><div class="card-head"><h3>Conversation</h3><span class="meta">${plural(d.messages.length, "message")}</span></div><div class="card-body">
        ${d.messages.length ? `${thread(d.messages)}` : `<p class="muted">Nothing sent yet. Every first email needs your approval before it goes out.</p>`}</div></div></div>
      <div class="stack"><div class="card"><div class="card-head"><h3>Drafts</h3></div><div class="list">${d.drafts.map((x) => `<a class="list-item click" href="#/approvals?draft=${x.id}"><div class="grow"><div class="title truncate">${esc(x.subject)}</div><div class="sub">${KIND_LABEL[x.kind]} · ${relTime(x.updated_at)}</div></div><span class="pill ${{ draft: "accent", approved: "accent", sent: "green", rejected: "amber" }[x.status] || ""}">${esc(x.status === "draft" ? "Awaiting approval" : x.status)}</span></a>`).join("") || '<div class="card-body muted">No drafts.</div>'}</div></div>
      <div class="card"><div class="card-head"><h3>Meetings</h3><a class="link small" href="#/meetings">Meetings</a></div><div class="list">${d.meetings.map((m) => `<div class="list-item"><div class="grow"><div class="title">${fmtIST(m.start_utc)}</div><div class="sub">30 min · ${esc(m.provider === "demo" ? "Demo calendar" : "Google Calendar")}</div></div>${m.simulated ? '<span class="tag sim">Simulated</span>' : ""}<span class="pill ${{ confirmed: "green", tentative: "amber" }[m.status] || ""}">${esc(MEETING_LABEL[m.status] || m.status)}</span></div>`).join("") || '<div class="card-body muted">No meetings.</div>'}</div></div></div></div>`;
  } else {
    tb.innerHTML = `<div class="grid-2"><div class="card"><div class="card-head"><h3>Agent history</h3><span class="meta">${plural(d.events.length, "event")}</span></div><div class="timeline">${d.events.map((e) => eventRow(e, { showCompany: false })).join("") || empty({ title: "No activity" })}</div></div>
      <div class="card"><div class="card-head"><h3>Tasks</h3></div><div class="table-wrap"><table class="table"><thead><tr><th>Agent</th><th>Status</th><th>Tries</th><th>When</th></tr></thead><tbody>
      ${d.tasks.map((t) => `<tr><td>${esc(agentLabel(t.agent))}${t.error ? `<div class="sub-cell" style="color:var(--red)">${esc(t.error)}</div>` : t.summary ? `<div class="sub-cell">${esc(t.summary)}</div>` : ""}</td><td>${taskPill(t.status)}</td><td>${t.attempts}/${t.max_attempts}</td><td class="faint small nowrap">${relTime(t.finished_at || t.started_at || t.created_at)}</td></tr>`).join("")}</tbody></table></div></div></div>`;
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
    return `<details class="msg ${out ? "out" : "in"} collapsed"><summary class="msg-head"><span class="truncate">${out ? "<b>You</b>" : "<b>Prospect</b>"} · ${fmtDateTime(m.created_at)} · <span class="faint">${esc((m.body || "").replace(/\s+/g, " ").slice(0, 90))}…</span></span>${out ? "" : classPill(m.classification)}</summary>
      <div class="msg-body">${esc(m.body)}</div></details>`;
  }
  return `<div class="msg ${out ? "out" : "in"}"><div class="msg-head"><span>${out ? `<b>You</b> → prospect` : `<b>Prospect</b> → you`} · ${fmtDateTime(m.created_at)}</span>
    <span class="row">${out ? (m.delivery === "simulated" ? '<span class="tag sim" title="Recorded in the simulated outbox — no email left this machine">Simulated send</span>' : '<span class="tag">SMTP</span>') : (m.delivery === "inbound-simulated" ? '<span class="tag sim">Simulated reply</span>' : "")}</span></div>
    ${m.subject ? `<div class="msg-head" style="color:var(--text);font-weight:500">${esc(m.subject)}</div>` : ""}<div class="msg-body">${esc(m.body)}</div>
    ${!out ? `<div class="msg-foot">${classPill(m.classification)}${m.confidence != null ? `<span class="faint">${pct(m.confidence)}</span>` : ""}${engineTag(m.engine)}${m.next_action ? `<span>→ ${esc(m.next_action)}</span>` : ""}${m.needs_human ? '<span class="pill amber">Needs you</span>' : ""}</div>` : ""}</div>`;
}

async function companyAction(btn, act, c, reload) {
  if (act === "find-contact") return withBusy(btn, async () => { await api("POST", `/api/companies/${c.id}/resume`, { stage: "contacts" }); toast("Looking up the decision-maker's email"); reload(); });
  if (act === "resume") return withBusy(btn, async () => { await api("POST", `/api/companies/${c.id}/resume`, {}); toast("Pipeline resumed"); reload(); });
  if (act === "qualify" || act === "disqualify") {
    const decision = act === "qualify" ? "qualified" : "disqualified";
    return modal({ title: act === "qualify" ? "Qualify this company anyway?" : "Disqualify this company?", desc: "Your decision is recorded next to the agent's assessment.",
      body: `<div class="field"><label for="note">Reason (optional)</label><input id="note" class="input" placeholder="e.g. Known from a referral"></div>`, confirm: act === "qualify" ? "Qualify" : "Disqualify",
      onConfirm: async (ov) => { await api("POST", `/api/companies/${c.id}/override`, { decision, note: $("#note", ov).value }); toast(act === "qualify" ? "Qualified — finding a contact" : "Marked as not a fit"); reload(); } });
  }
  if (act === "add-contact") return addContactModal(c, reload);
  if (act === "follow-up") return withBusy(btn, async () => { const r = await api("POST", `/api/companies/${c.id}/follow-up`); toast("Follow-up drafted — review it before sending"); location.hash = `#/approvals?draft=${r.draft_id}`; });
  if (act === "reply") return simulateReplyModal(c, reload);
  if (act === "crm") return withBusy(btn, async () => { await api("POST", `/api/companies/${c.id}/crm-sync`); toast("CRM sync queued"); setTimeout(reload, 1200); });
  if (act === "more") {
    const pre = !["sent", "replied", "meeting_pending", "meeting_booked", "nurture", "follow_up_due", "opted_out", "closed_lost"].includes(c.status);
    const rerun = (stage, label) => ({ label, icon: "refresh", disabled: !pre, onClick: async () => { try { await api("POST", `/api/companies/${c.id}/resume`, { stage }); toast(`${label} queued`); reload(); } catch (e) { toast(e.message, "error"); } } });
    return openMenu(btn, [rerun("research", "Re-run research"), rerun("qualify", "Re-qualify"), rerun("contacts", "Find contacts again"), rerun("personalize", "Write a new draft"),
      { label: "Sync CRM now", icon: "refresh", onClick: () => companyAction(btn, "crm", c, reload) }, ...(pre ? [] : [{ hint: "Research stages are locked after outreach." }])]);
  }
}

function addContactModal(c, reload) {
  return modal({ title: "Add a contact", desc: `Added manually for ${esc(c.name)}. The email is marked unverified.`,
    body: `<div class="field"><label for="cn">Full name</label><input id="cn" class="input" autocomplete="off"></div>
      <div class="field"><label for="ct">Title</label><input id="ct" class="input" placeholder="e.g. Head of Security"></div>
      <div class="field"><label for="ce">Work email</label><input id="ce" class="input" type="email"></div>
      <div class="field"><label for="cp">Profile URL (optional)</label><input id="cp" class="input" type="url"></div>`, confirm: "Add contact",
    onConfirm: async (ov) => { await api("POST", `/api/companies/${c.id}/contacts`, { name: $("#cn", ov).value, title: $("#ct", ov).value, email: $("#ce", ov).value, profile_url: $("#cp", ov).value || null }); toast("Contact added"); reload(); } });
}

async function simulateReplyModal(c, reload) {
  const templates = await api("GET", "/api/demo/reply-templates");
  return modal({ title: "Simulate an incoming reply", wide: true,
    desc: "No inbox is connected, so replies are entered here. They are labelled <span class='tag sim'>Simulated reply</span> and go through the real Reply Intelligence agent.",
    body: `<div class="row wrap" style="gap:6px">${templates.map((t) => `<button class="chip btnlike" data-t="${t.id}">${esc(t.label)}</button>`).join("")}</div>
      <div class="field"><label for="rb">Reply text</label><textarea id="rb" class="textarea" rows="6" placeholder="Paste or write the prospect's reply"></textarea></div>`,
    confirm: "Process reply",
    onOpen: (ov) => $$("[data-t]", ov).forEach((b) => b.onclick = () => { $$("[data-t]", ov).forEach((x) => x.classList.remove("on")); b.classList.add("on"); $("#rb", ov).value = templates.find((t) => t.id === b.dataset.t).body; }),
    onConfirm: async (ov) => { await api("POST", `/api/companies/${c.id}/replies`, { body: $("#rb", ov).value }); toast("Reply received — the agent is classifying it"); setTimeout(reload, 300); } });
}

// ------------------------------------------------------------------ Approvals
async function pageApprovals(main, r) {
  const drafts = await api("GET", "/api/drafts?status=draft,approved");
  if (!drafts.length) {
    const rv = state.review || {}, did = [[rv.send, "sent"], [rv.approve, "approved to send later"], [rv.discard, "rejected"]].filter(([n]) => n).map(([n, w]) => `${n} ${w}`);
    main.innerHTML = page(head("Approvals", "Every email the agent writes waits here for you. Nothing is sent without your approval."),
      rv.done ? `<div class="card queue-done"><div class="qd-mark" aria-hidden="true"><svg viewBox="0 0 52 52"><circle cx="26" cy="26" r="23"/><path d="m16 27 7 7 14-15"/></svg></div>
          <h2>Queue cleared</h2><p class="muted">You reviewed ${plural(rv.done, "email")} in this sitting${did.length ? `: ${did.join(", ")}` : ""}. Nothing else is waiting on you here.</p>
          <p class="small faint">Replies land in the inbox, and the agent drafts the answer for you to approve. New drafts appear here as soon as they are written.</p>
          <div class="actions"><a class="btn primary" href="#/inbox">Open inbox</a><a class="btn" href="#/meetings">See meetings</a><a class="btn" href="#/overview">Back to overview</a></div></div>`
      : `<div class="card">${empty({ ic: "check", title: "You're all caught up", text: "Every draft has been reviewed. Replies from prospects land in the inbox; new drafts appear here as the agent writes them.",
        actions: '<a class="btn primary" href="#/inbox">Open inbox</a><a class="btn" href="#/meetings">See meetings</a><a class="btn" href="#/discovery">Import more companies</a>' })}</div>`);
    state.live = async () => { if (state.meta?.awaiting_approval) await pageApprovals(main, r); };
    return;
  }
  // Tabs on the work card filter the queue by kind of email; the selected draft opens beside it.
  const kind = r.query.kind || "";
  const KINDS = [["", "All"], ["reply", "Replies"], ["initial", "First emails"], ["follow_up", "Follow-ups"]];
  const shown = drafts.filter((x) => !kind || x.kind === kind);
  const list = shown.length ? shown : drafts;
  const selectedId = +(r.query.draft || 0) && list.some((x) => x.id === +r.query.draft) ? +r.query.draft : list[0].id;
  // Switching drafts: keep the current email (and the queue's scroll) on screen until the next one has loaded,
  // so moving through the queue never flashes a loading skeleton.
  const oldEditor = $("#editor", main), prevScroll = $("#queue", main)?.scrollTop || 0;
  const prevEditor = !oldEditor ? "" : $(".send-away, .discard", oldEditor) ? " " : oldEditor.innerHTML; // a sent/rejected email stays gone
  main.innerHTML = page(head("Approvals", `${plural(drafts.length, "email")} waiting. Nothing is sent without your approval; your edits teach the agent.`,
      `<span class="kbd-hint" title="J / K move through the queue · Ctrl+Enter approves and sends"><kbd>J</kbd><kbd>K</kbd><kbd>Ctrl</kbd><kbd>Enter</kbd></span>`),
    `<section class="card work"><div class="work-tabs" role="tablist">${KINDS.map(([k, l]) => { const n = drafts.filter((x) => !k || x.kind === k).length;
        return n || !k ? `<a role="tab" class="${kind === k ? "active" : ""}" href="#/approvals${k ? `?kind=${k}` : ""}">${l} <span class="n">${n}</span></a>` : ""; }).join("")}</div>
      <div class="work-head"><h3>Review queue</h3>${(() => { const done = state.review?.done || 0, left = drafts.length;
        return `<div class="review-progress" title="Drafts you have handled since opening the app"><span>${done ? `Reviewed <b>${done}</b> · ` : ""}<b>${left}</b> left</span><span class="bar"><span style="width:${done ? Math.round((100 * done) / (done + left)) : 0}%"></span></span></div>`; })()}</div>
      <div class="split three" style="padding:8px 16px 16px"><div class="wlist sticky" id="queue" role="listbox" aria-label="Drafts waiting for approval">
      ${list.map((x) => `<a class="witem ${x.id === selectedId ? "selected" : ""}" href="#/approvals?draft=${x.id}${kind ? `&kind=${kind}` : ""}" data-q="${x.id}" role="option" aria-selected="${x.id === selectedId}">
        ${face({ name: x.company.name }, "avatar")}<div style="min-width:0"><div class="title">${esc(x.company.name)}</div><div class="sub">${esc(x.subject)}</div>
        <div class="row" style="margin-top:5px;gap:6px">${x.status === "approved" ? '<span class="pill accent">Approved · not sent</span>' : ""}${x.edited ? '<span class="pill plain">Edited</span>' : ""}${demoTag(x.company)}</div></div>
        <div style="display:grid;justify-items:end;gap:4px"><span class="pill ${x.kind === "reply" ? "blue" : "accent"} plain">${KIND_LABEL[x.kind]}</span><span class="faint small nowrap">${relTime(x.created_at)}</span></div></a>`).join("")}
    </div><div id="editor">${prevEditor || skeleton(8)}</div><div id="why"></div></div></section>`);
  if (prevScroll) $("#queue", main).scrollTop = prevScroll;
  $$("[data-q]").forEach((a) => a.onclick = (e) => {
    if (state.dirty && !confirm("Discard your unsaved edits?")) { e.preventDefault(); return; }
    state.dirty = false;
  });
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
function linkEvidence(textarea, evidence) {
  const wrap = textarea.closest(".hl-wrap"), back = wrap && $(".hl-back", wrap);
  const items = $$("#why .ev-item");
  if (!back || !evidence?.length || !items.length) return { refresh() {} };
  // the backdrop must lay text out exactly like the textarea
  const cs = getComputedStyle(textarea);
  for (const p of ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft", "borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth", "tabSize"]) back.style[p] = cs[p];
  let active = null;
  const match = (ev) => {
    const want = tokensOf(`${ev.claim} ${ev.snippet || ""}`);
    let best = null;
    for (const s of sentenceSpans(textarea.value)) {
      let hit = 0; for (const w of tokensOf(s.text)) if (want.has(w)) hit++;
      if (hit >= 2 && (!best || hit > best.hit)) best = { ...s, hit };
    }
    return best;
  };
  const paint = () => {
    const t = textarea.value, span = active == null ? null : match(evidence[active]);
    back.innerHTML = span ? `${esc(t.slice(0, span.start))}<mark>${esc(t.slice(span.start, span.end))}</mark>${esc(t.slice(span.end))}\n` : `${esc(t)}\n`;
  };
  const label = () => items.forEach((el) => {
    const s = match(evidence[+el.dataset.ev]);
    $(".ev-use", el).textContent = s ? `Used in: “${s.text.length > 60 ? `${s.text.slice(0, 57)}…` : s.text}”` : "Not used in this email";
    el.classList.toggle("unused", !s);
  });
  const on = (el) => { active = +el.dataset.ev; items.forEach((x) => x.classList.toggle("lit", x === el)); paint(); };
  const off = () => { active = null; items.forEach((x) => x.classList.remove("lit")); paint(); };
  items.forEach((el) => { el.onmouseenter = () => on(el); el.onfocus = () => on(el); el.onmouseleave = off; el.onblur = off; });
  label(); paint();
  return { refresh() { label(); paint(); } };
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
  return got && Date.now() - got.t < 20000 ? got.d : api("GET", `/api/drafts/${id}`);
}

async function renderEditor(id, main, r) {
  const d = await loadDraft(id);
  { const ids = $$("#queue [data-q]").map((a) => +a.dataset.q), at = ids.indexOf(+id); prefetchDrafts([ids[at + 1], ids[at + 2]].filter((x) => x && !draftCache.get(x))); }
  const ct = d.contact || {};
  const isApproved = d.status === "approved";
  const regenerating = { v: false };
  $("#editor").innerHTML = `<div class="card email-card">
    <div class="email-head"><span class="l">To</span><span class="row wrap">${ct.name ? `<b>${esc(ct.name)}</b> <span class="mono faint">&lt;${esc(ct.email)}&gt;</span> ${emailStatus(ct.email_status)}` : '<span class="error-text">No recipient — add a contact first</span>'}</span>
      <span class="l">Company</span><span><a class="link" href="#/company/${d.company.id}">${esc(d.company.name)}</a> ${demoTag(d.company)} <span class="faint">· ${esc(ct.title || "")}</span></span>
      <label class="l" for="subj">Subject</label><input id="subj" class="input email-subject" value="${esc(d.subject)}" aria-label="Subject"></div>
    ${d.inbound ? `<div style="padding:12px 18px;border-bottom:1px solid var(--border);background:var(--surface-2)"><div class="faint small" style="margin-bottom:4px">In reply to · ${classPill(d.inbound.classification)}</div><div class="small pre muted">${esc(d.inbound.body)}</div></div>` : ""}
    <div class="hl-wrap"><div class="hl-back" aria-hidden="true"></div><textarea id="body" class="textarea email-body" aria-label="Email body" spellcheck="true">${esc(d.body)}</textarea></div>
    ${d.preferences_applied?.length ? `<div style="padding:0 18px 12px" class="row wrap"><span class="faint small">From your preferences:</span>${d.preferences_applied.map((p) => `<span class="chip on">${esc(p)}</span>`).join("")}</div>` : ""}
    <div class="email-foot"><div class="row">
        ${d.kind === "initial" ? `<button class="btn" id="regen">${icon("wand")}Regenerate ${icon("chevron", "sm")}</button>` : ""}
        <button class="btn danger" id="reject">Reject</button></div>
      <div class="row"><span class="small faint" id="wc"></span><span class="kbd-hint" title="Ctrl+Enter approves & sends · J / K move through the queue"><kbd>Ctrl</kbd><kbd>Enter</kbd></span><button class="btn" id="save" disabled>Save</button>
        ${isApproved ? `<button class="btn primary" id="send">${icon("send")}Send now</button>` : `<button class="btn" id="approve">Approve</button><button class="btn primary" id="approve-send" title="Ctrl+Enter">${icon("send")}Approve & send</button>`}</div></div></div>
    ${isApproved ? `<div class="notice info" style="margin-top:12px">${icon("info")}<div>Approved ${relTime(d.approved_at)} but not sent. Editing it again revokes the approval.</div></div>` : ""}
    ${d.company.is_demo ? `<p class="hint" style="margin-top:10px">${icon("info", "sm")} Demo company: sending is simulated and recorded in the outbox — no email leaves this machine.</p>` : ""}`;

  const qual = d.qualification;
  $("#why").innerHTML = `<div class="stack sticky">
    <div class="card"><div class="card-head"><h3>Why this email</h3><span class="row">${engineTag(d.engine)}${d.confidence != null ? `<span class="meta">${pct(d.confidence)}</span>` : ""}</span></div>
      <div class="card-body"><p class="muted small">${esc(d.rationale || "—")}</p>
      ${d.meeting ? `<div class="notice ${d.meeting.status === "tentative" ? "warn" : "ok"}" style="margin-top:10px">${icon("calendar")}<div>${fmtIST(d.meeting.start_utc)} is held as <b>${esc(d.meeting.status)}</b>${d.meeting.simulated ? " on the demo calendar" : ""}. Sending this confirms it.</div></div>` : ""}</div>
      ${d.evidence.length ? `<div class="evidence" style="border-top:1px solid var(--border)">${d.evidence.map((e, i) => `<div class="ev-item" tabindex="0" data-ev="${i}"><span class="ev-use small faint"></span><div class="row"><span class="tag ${e.kind}">${e.kind}</span><span class="small"><b>${esc(e.claim)}</b></span></div>${e.snippet ? `<blockquote class="small">“${esc(e.snippet)}”</blockquote>` : ""}<div class="meta">${e.source_url ? `<a class="link" href="${esc(e.source_url)}" target="_blank" rel="noopener">${esc(pagePath(e.source_url))}</a>` : ""}${e.origin === "demo" ? '<span class="tag demo">Demo</span>' : ""}</div></div>`).join("")}</div>` : ""}</div>
    ${qual ? `<div class="card"><div class="card-head"><h3>ICP fit</h3><span class="row">${scoreCell(qual.score)}</span></div><div class="card-body"><p class="small muted">${esc(qual.rationale.split(". ")[0])}.</p>
      <a class="link small" href="#/company/${d.company.id}" style="display:inline-block;margin-top:8px">See all ${qual.criteria.length} criteria</a></div></div>` : ""}
    <details class="card versions"><summary class="card-head"><h3>Versions</h3><span class="meta">${d.versions.length}</span></summary><div class="list">${d.versions.slice().reverse().map((v) => `<div class="list-item"><div class="grow"><div class="title small">v${v.version} · ${v.author === "human" ? "You" : "Agent"}</div><div class="sub">${esc(v.note || "")}</div></div><span class="faint small">${relTime(v.created_at)}</span></div>`).join("")}</div></details></div>`;

  const subj = $("#subj"), body = $("#body"), save = $("#save");
  const wc = () => {
    $("#wc").textContent = `${(body.value.match(/\b[\w'’-]+\b/g) || []).length} words`;
    body.style.height = "auto"; body.style.height = `${Math.max(320, body.scrollHeight + 4)}px`;
  };
  wc();
  const evidenceLink = linkEvidence(body, d.evidence);
  const markDirty = () => { state.dirty = subj.value !== d.subject || body.value !== d.body; save.disabled = !state.dirty; wc(); evidenceLink.refresh(); };
  subj.oninput = markDirty; body.oninput = markDirty;
  // Sending answers the click with a brief exit (the email lifts away, its queue row folds shut) and the next draft
  // appears at once. Rejecting drops the card instead. Kept short: this runs once per draft, dozens of times.
  const after = async (msg, how = "send", action = null) => {
    state.dirty = false; draftCache.clear();
    state.review = state.review || { done: 0 }; state.review.done += 1; // progress shown in the queue header
    state.review[how] = (state.review[how] || 0) + 1;  // send / approve / discard, for the end-of-queue summary
    await Promise.all([motionOut($("#editor > .card"), how === "send" ? "send-away" : "discard"), motionOut($("#queue .selected"), "leaving")]);
    toast(msg, "ok", action);
    const kind = r.query.kind; history.replaceState(null, "", `#/approvals${kind ? `?kind=${kind}` : ""}`);
    await pageApprovals(main, { ...r, query: kind ? { kind } : {} });
  };
  const who = ct.name || d.company.name;
  const sentMsg = (res) => `${d.kind === "reply" ? "Reply" : "Email"} sent to ${who}${res.delivery === "simulated" ? " (simulated: demo outbox)" : ""}. ${d.meeting ? "The meeting is confirmed." : "If they don't reply, a follow-up draft will appear here."}`;
  const convo = { label: "View conversation", href: `#/inbox?c=${d.company.id}` };

  save.onclick = () => withBusy(save, async () => { await api("PUT", `/api/drafts/${id}`, { subject: subj.value, body: body.value }); state.dirty = false; draftCache.clear(); toast("Draft saved"); await renderEditor(id, main, r); });
  // Sending can't be undone (the email has left), so the button confirms it plainly instead of offering Undo.
  const approve = (send, btn) => async () => {
    const res = await api("POST", `/api/drafts/${id}/approve`, { subject: subj.value, body: body.value, send });
    await doneMorph(btn, send ? (res.delivery === "simulated" ? "Sent (demo)" : "Sent") : "Approved");
    await after(send ? sentMsg(res) : `Approved. It stays in the queue until you send it.`, send ? "send" : "approve", send ? convo : null);
  };
  $("#approve") && ($("#approve").onclick = (e) => withBusy(e.currentTarget, approve(false, e.currentTarget)));
  $("#approve-send") && ($("#approve-send").onclick = (e) => withBusy(e.currentTarget, approve(true, e.currentTarget)));
  $("#send") && ($("#send").onclick = (e) => { const btn = e.currentTarget; withBusy(btn, async () => {
    if (state.dirty) throw new Error("You edited this approved email. Approve the new version first, then send it.");
    const res = await api("POST", `/api/drafts/${id}/send`);
    await doneMorph(btn, res.delivery === "simulated" ? "Sent (demo)" : "Sent");
    await after(sentMsg(res), "send", convo);
  }); });
  $("#reject").onclick = () => modal({ title: "Reject this draft?", desc: "It stays on record. You can regenerate a new version afterwards.", danger: true, confirm: "Reject",
    body: `<div class="field"><label for="why-r">Reason (optional)</label><input id="why-r" class="input" placeholder="e.g. Wrong angle for this company"></div>`,
    onConfirm: async (ov) => { await api("POST", `/api/drafts/${id}/reject`, { reason: $("#why-r", ov).value }); ov.remove();
      await after(`Draft for ${d.company.name} rejected.`, "discard", [
        { label: "Undo", undo: async () => { await api("POST", `/api/drafts/${id}/restore`); if (state.review?.done) { state.review.done -= 1; state.review.discard = Math.max(0, (state.review.discard || 0) - 1); } draftCache.clear(); toast(`Draft for ${d.company.name} is back in your queue`); const want = `#/approvals?draft=${id}`; if (location.hash === want) route(); else location.hash = want; } },
        { label: "Open company", href: `#/company/${d.company.id}` }]); } });
  $("#regen")?.addEventListener("click", (e) => openMenu(e.currentTarget, [
    { hint: "Rewrite with an instruction (your learned preferences still apply)" },
    ...[["shorter", "Make it shorter"], ["stronger", "Stronger personalization"], ["warmer", "Warmer tone"], ["formal", "More formal"], [null, "Just regenerate"]]
      .map(([k, l]) => ({ label: l, icon: "wand", onClick: () => regenerate(k) }))]));
  async function regenerate(instruction) {
    if (state.dirty && !confirm("Regenerating replaces your unsaved edits. Continue?")) return;
    state.dirty = false; regenerating.v = true;
    $("#editor .card").style.opacity = ".55";
    try {
      await api("POST", `/api/drafts/${id}/regenerate`, { instruction });
      for (let i = 0; i < 60; i++) {
        await new Promise((res) => setTimeout(res, 700));
        const nd = await api("GET", `/api/drafts/${id}`);
        if (nd.versions.length > d.versions.length || nd.status !== d.status) { toast("New version ready"); return renderEditor(id, main, r); }
      }
      toast("Still working — check back in a moment", "error");
    } catch (e) { toast(e.message, "error"); $("#editor .card").style.opacity = "1"; }
  }
  body.onkeydown = subj.onkeydown = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); ($("#approve-send") || $("#send"))?.click(); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (!save.disabled) save.click(); }
  };
  state.live = null;
}

// ------------------------------------------------------------------ Inbox
async function pageInbox(main, r) {
  const filter = r.query.f || "all";
  const items = await api("GET", `/api/inbox?filter=${filter === "all" ? "all" : filter}`);
  const sel = items.find((x) => x.company.id === +r.query.c) || items[0];
  main.innerHTML = page(head("Inbox", "Conversations with contacted prospects. The agent classifies each reply and proposes the next step; you approve anything it sends."),
    `<section class="card work"><div class="work-tabs" role="tablist">${[["all", "All"], ["needs_action", "Needs action"], ["replied", "Replied"], ["awaiting", "Awaiting reply"]].map(([k, l]) => `<button role="tab" class="${filter === k ? "active" : ""}" data-f="${k}">${l}</button>`).join("")}</div>
    <div class="work-head"><h3>Conversations</h3><span class="faint small">${plural(items.length, "company")}</span></div>
    ${items.length ? `<div class="split" style="padding:8px 16px 16px"><div class="wlist sticky">${items.map((it) => {
      const last = it.messages[it.messages.length - 1];
      return `<a class="witem ${sel && it.company.id === sel.company.id ? "selected" : ""}" href="#/inbox?f=${filter}&c=${it.company.id}">${face({ name: it.company.name }, "avatar")}<div style="min-width:0">
        <div class="title">${esc(it.company.name)}</div>
        <div class="sub">${last.direction === "out" ? "You: " : ""}${esc(last.body.replace(/\s+/g, " ").slice(0, 80))}</div>
        <div class="row" style="margin-top:6px;gap:6px">${it.company.status === "meeting_booked" ? statusPill("meeting_booked", "Meeting booked") : it.company.opted_out ? statusPill("opted_out", "Opted out") : it.last_inbound ? classPill(it.last_inbound.classification) : '<span class="pill plain">Awaiting reply</span>'}${it.pending_drafts.length ? '<span class="pill accent">Draft ready</span>' : ""}${demoTag(it.company)}</div></div><span class="faint small nowrap" style="align-self:start">${relTime(last.created_at)}</span></a>`;
    }).join("")}</div><div id="conv"></div></div></section>`
      : `<div class="work-body single">${empty({ ic: "inbox", title: filter === "all" ? "No conversations yet" : "Nothing here", text: filter === "all" ? "Approved emails you send appear here, along with prospects' replies." : "Try another filter." })}</div></section>`}`);
  $$("[data-f]").forEach((b) => b.onclick = () => location.hash = `#/inbox?f=${b.dataset.f}`);
  if (!sel) { state.live = null; return; }
  const c = sel.company;
  const reload = () => pageInbox(main, { ...r, query: { ...r.query, c: c.id } });
  const canFollow = ["sent", "follow_up_due", "nurture"].includes(c.status) && !sel.pending_drafts.length;
  $("#conv").innerHTML = `<div class="card"><div class="card-head"><div><h3><a href="#/company/${c.id}">${esc(c.name)}</a> ${demoTag(c)}</h3><div class="small muted">${c.contact ? `${esc(c.contact.name)} · ${esc(c.contact.title)}` : ""}</div></div>
      <div class="row">${statusPill(c.status, c.status_label)}</div></div>
    <div class="card-body"><div class="row between wrap conv-next"><span class="muted small">Next: <b style="color:var(--text)">${esc(c.next_action || "—")}</b>${c.follow_up_due ? ` · follow-up due ${relTime(c.follow_up_due)}` : ""}</span>
      <div class="actions">${sel.pending_drafts.map((p) => `<a class="btn primary sm" href="#/approvals?draft=${p.id}">${icon("mailcheck", "sm")}Review ${KIND_LABEL[p.kind].toLowerCase()}</a>`).join("")}
        ${canFollow ? '<button class="btn sm" id="fu">Draft follow-up</button>' : ""}${c.opted_out ? "" : `<button class="btn sm" id="sim">${icon("inbox", "sm")}Simulate reply</button>`}</div></div>
      ${thread(sel.messages)}</div></div>`;
  $("#sim")?.addEventListener("click", () => simulateReplyModal(c, reload));
  $("#fu")?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => { const res = await api("POST", `/api/companies/${c.id}/follow-up`); toast("Follow-up drafted"); location.hash = `#/approvals?draft=${res.draft_id}`; }));
  state.live = async () => { if (sel.messages.some((m) => m.direction === "in" && !m.classification) || agentsBusy()) await reload(); };
}

// ------------------------------------------------------------------ Meetings
async function pageMeetings(main) {
  const [data, companies, busy] = await Promise.all([api("GET", "/api/meetings"), api("GET", "/api/companies?status=sent,replied,meeting_pending,meeting_booked,nurture,follow_up_due&sort=name"), api("GET", "/api/calendar/busy?days=9")]);
  const now = Date.now();
  const upcoming = data.meetings.filter((m) => m.status !== "cancelled" && new Date(m.end_utc).getTime() > now);
  const past = data.meetings.filter((m) => !upcoming.includes(m));
  const rules = data.rules;
  const meetingRow = (m, actions = true) => `<div class="list-item"><div style="width:62px;text-align:center;border:1px solid var(--border);border-radius:8px;padding:4px 0;flex:none">
      <div class="faint small">${new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", month: "short" }).format(new Date(m.start_utc))}</div><div style="font-size:18px;font-weight:600;line-height:1.1">${new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", day: "numeric" }).format(new Date(m.start_utc))}</div></div>
    <div class="grow"><div class="title"><a href="#/company/${m.company_id}">${esc(m.company)}</a> ${m.is_demo ? '<span class="tag demo">Demo</span>' : ""}</div>
      <div class="sub">${fmtIST(m.start_utc)} · 30 min${m.contact_name ? ` · ${esc(m.contact_name)}, ${esc(m.contact_title || "")}` : ""}</div>
      <div class="row" style="margin-top:6px;gap:6px"><span class="pill ${{ confirmed: "green", tentative: "amber", cancelled: "" }[m.status]}">${m.status === "tentative" ? "Tentative — awaiting confirmation email" : esc(MEETING_LABEL[m.status] || m.status)}</span>${m.simulated ? '<span class="tag sim" title="Booked on the demo calendar; no real calendar event was created">Simulated</span>' : '<span class="tag">Google Calendar</span>'}</div></div>
    ${actions && m.status !== "cancelled" ? `<div class="row"><button class="btn sm" data-resched="${m.id}">Reschedule</button><button class="btn sm danger" data-cancelm="${m.id}">Cancel</button></div>` : ""}</div>`;
  const mtab = state.mtTab === "past" && past.length ? "past" : "upcoming";
  main.innerHTML = page(head("Meetings", upcoming.length ? `Next intro call: ${esc(upcoming[0].company)}, ${fmtIST(upcoming[0].start_utc)}.` : "Intro calls the agent arranged. Every time is checked against your scheduling rules before anything is held."),
    `<div class="summary">
      <section class="card feature wk-card" aria-label="Your next five working days"><div class="feature-head"><div><div class="k">Your next 5 working days</div><div class="v">${upcoming.length} <small class="faint" style="font-size:14px;font-family:var(--font)">${upcoming.length === 1 ? "meeting" : "meetings"} booked</small></div>${upcoming.length ? '<div class="wk-count" id="wk-count" aria-live="off"></div>' : ""}</div>
          <div class="legend"><span><i class="lg meet"></i>Meeting</span><span><i class="lg tent"></i>Tentative</span><span><i class="lg busy"></i>Busy</span></div></div>
        <div id="week3d" class="wk-host"></div>
        <p class="rules-line">30 min · Mon–Fri · 10:00–18:00 IST · ${rules.buffer_minutes}-min gap · ${rules.min_lead_hours} h notice · ${data.calendar.simulated ? "demo calendar" : esc(data.calendar.label)} · <a class="link" href="#/settings">Change rules</a></p></section>
      <section class="card"><div class="card-head"><h3>Book a meeting</h3></div><div class="card-body" style="display:grid;gap:14px">
        ${companies.length ? `<div class="field"><label for="bk-co">Prospect</label><select id="bk-co" class="select">${companies.filter((x) => !x.opted_out).map((x) => `<option value="${x.id}">${esc(x.name)}${x.is_demo ? " (demo)" : ""}</option>`).join("")}</select></div>
        <div class="field"><span class="label">Free times that follow every rule</span><div class="slot-grid" id="bk-slots"><span class="hint">Finding free times…</span></div></div>
        <div class="field"><label for="bk-custom">Or pick a time (IST)</label><input id="bk-custom" type="datetime-local" class="input" step="1800"></div>
        <div id="bk-check"></div><div><button class="btn primary" id="bk-go" disabled>${icon("calendar")}Book meeting</button></div>`
        : '<p class="muted small">Meetings can be booked once you have contacted a prospect.</p>'}</div></section>
    </div>
    <section class="card work"><div class="work-tabs" role="tablist"><button role="tab" data-mt="upcoming" class="${mtab === "upcoming" ? "active" : ""}">Upcoming <span class="n">${upcoming.length}</span></button>${past.length ? `<button role="tab" data-mt="past" class="${mtab === "past" ? "active" : ""}">Past and cancelled <span class="n">${past.length}</span></button>` : ""}</div>
      <div class="work-head"><h3>${mtab === "upcoming" ? "Upcoming intro calls" : "Past and cancelled"}</h3></div>
      <div class="list" style="padding:0 8px 8px">${(mtab === "upcoming" ? upcoming : past).map((m) => meetingRow(m, mtab === "upcoming")).join("") || empty({ ic: "calendar", title: "No upcoming meetings", text: "When a prospect agrees to talk, the agent proposes rule-checked times and holds the slot. Reply drafts with times appear in Approvals." , actions: '<a class="btn" href="#/inbox">Open inbox</a>' })}</div></section>`);
  $$("[data-mt]").forEach((b) => b.onclick = () => { state.mtTab = b.dataset.mt; pageMeetings(main); });
  // drawn once with its free slots (loadSlots below) so the arrival plays cleanly; without a booking form, draw it now
  if (!$("#bk-co")) mountWeek($("#week3d"), busy, upcoming, [], { company: () => null });
  // a live countdown to the next call: the one thing this page should make you aware of
  const nextUp = upcoming.filter((m) => m.status !== "tentative").sort((a, b) => new Date(a.start_utc) - new Date(b.start_utc))[0];
  if (nextUp && $("#wk-count")) {
    const tick = () => {
      const el = $("#wk-count"); if (!el) { clearInterval(timer); return; }
      const ms = new Date(nextUp.start_utc) - Date.now();
      if (ms <= 0) { el.innerHTML = `<i class="wk-live"></i>${new Date(nextUp.end_utc) > new Date() ? "Happening now" : "Just ended"}: <b>${esc(nextUp.company)}</b>`; return; }
      const dd = Math.floor(ms / 86400000), hh = Math.floor(ms / 3600000) % 24, mm = Math.floor(ms / 60000) % 60, ss = Math.floor(ms / 1000) % 60;
      const parts = dd ? `${dd}d ${hh}h ${String(mm).padStart(2, "0")}m` : hh ? `${hh}h ${String(mm).padStart(2, "0")}m ${String(ss).padStart(2, "0")}s` : `${mm}m ${String(ss).padStart(2, "0")}s`;
      el.innerHTML = `<i class="wk-live"></i>Next: <b>${esc(nextUp.company)}</b> in <span class="wk-t">${parts}</span>`;
    };
    const timer = setInterval(tick, 1000); tick();
  }

  let chosen = null;
  // what the week board needs to answer "can I book this time?" and to book from its popup
  const weekCtx = {
    company: () => $("#bk-co") ? { id: +$("#bk-co").value, name: ($("#bk-co").selectedOptions[0]?.textContent || "").replace(" (demo)", "") } : null,
    book: async (start) => {
      const co = weekCtx.company(), m = await api("POST", "/api/meetings", { company_id: co.id, start });
      state.justBooked = m.id;
      toast(`Intro call with ${co.name} booked for ${fmtIST(m.start_utc || start)}${m.simulated ? " (demo calendar)" : ""}.`, "ok", { label: "Open company", href: `#/company/${co.id}` });
      pageMeetings(main);
    },
  };
  const check = async (start) => {
    chosen = null; $("#bk-go").disabled = true;
    const res = await api("POST", "/api/meetings/validate", { start, company_id: +$("#bk-co").value });
    $("#bk-check").innerHTML = res.valid ? `<div class="notice ok">${icon("check")}<div>${esc(res.label)} is free and follows every rule.</div></div>`
      : `<div class="notice error">${icon("alert")}<div><b>${esc(res.label)} can't be booked:</b><ul style="margin:4px 0 0;padding-left:18px">${res.violations.map((v) => `<li>${esc(v)}</li>`).join("")}</ul></div></div>`;
    if (res.valid) {
      chosen = start; $("#bk-go").disabled = false;
      const who = $("#bk-co").selectedOptions[0]?.textContent.replace(" (demo)", "") || "";
      $("#bk-go").innerHTML = `${icon("calendar")}Book ${esc(res.label || state.bkLabel || "")}${who ? ` with ${esc(who)}` : ""}`;
    } else { $("#bk-go").innerHTML = `${icon("calendar")}Book meeting`; }
  };
  const loadSlots = async () => {
    if (!$("#bk-co")) return;
    const slots = await api("GET", `/api/meetings/slots?company_id=${$("#bk-co").value}&n=6`);
    // big tap targets: day on top, time below; picking one checks it immediately and names it on the Book button
    $("#bk-slots").innerHTML = slots.map((s) => { const [day, time] = s.label.split(", ");
      return `<button class="slot" data-slot="${esc(s.start)}" data-label="${esc(s.label)}"><span class="sd">${esc(day)}</span><span class="st">${esc(time || "")}</span><span class="sl">30 min</span></button>`; }).join("")
      || '<span class="hint">No free slots in the next two weeks. Pick a time below or change your rules in Settings.</span>';
    // the same free times stand on the 3D board as ghost blocks; clicking one there picks it here, and back
    const board = (sel = null) => {
      mountWeek($("#week3d"), busy, upcoming, slots.map((s) => ({ ...s, on: s.start === sel })), weekCtx);
      $("#week3d .wk3d")?.addEventListener("select", (e) => {
        const b = $(`[data-slot="${CSS.escape(e.detail)}"]`); if (!b) return;
        $$("[data-slot]").forEach((x) => x.classList.remove("on")); b.classList.add("on"); $("#bk-custom").value = ""; state.bkLabel = b.dataset.label; check(b.dataset.slot);
      });
    };
    $$("[data-slot]").forEach((b) => b.onclick = () => { $$("[data-slot]").forEach((x) => x.classList.remove("on")); b.classList.add("on"); $("#bk-custom").value = ""; state.bkLabel = b.dataset.label; check(b.dataset.slot); board(b.dataset.slot); });
    board();
  };
  if ($("#bk-co")) {
    $("#bk-co").onchange = () => { $("#bk-check").innerHTML = ""; loadSlots(); };
    $("#bk-custom").onchange = (e) => { $$("[data-slot]").forEach((x) => x.classList.remove("on")); if (e.target.value) check(e.target.value); };
    $("#bk-go").onclick = (e) => withBusy(e.currentTarget, async () => {
      const cid = +$("#bk-co").value, who = $("#bk-co").selectedOptions[0]?.textContent.replace(" (demo)", "") || "the prospect";
      const m = await api("POST", "/api/meetings", { company_id: cid, start: chosen });
      state.justBooked = m.id; // the new meeting rises out of the board on the next render
      toast(`Intro call with ${who} booked for ${fmtIST(m.start_utc || chosen)}${m.simulated ? " (demo calendar)" : ""}.`, "ok", { label: "Open company", href: `#/company/${cid}` });
      pageMeetings(main);
    });
    loadSlots();
  }
  $$("[data-cancelm]").forEach((b) => b.onclick = () => modal({ title: "Cancel this meeting?", danger: true, confirm: "Cancel meeting", cancel: "Keep it",
    body: `<div class="field"><label for="cr">Reason (optional)</label><input id="cr" class="input"></div>`,
    onConfirm: async (ov) => { await api("POST", `/api/meetings/${b.dataset.cancelm}/cancel`, { reason: $("#cr", ov).value }); toast("Meeting cancelled"); pageMeetings(main); } }));
  $$("[data-resched]").forEach((b) => b.onclick = async () => {
    const m = data.meetings.find((x) => x.id === +b.dataset.resched);
    const slots = await api("GET", `/api/meetings/slots?company_id=${m.company_id}&n=6`);
    let pick = null;
    modal({ title: `Reschedule ${m.company}`, desc: `Currently ${fmtIST(m.start_utc)}.`, confirm: "Reschedule",
      body: `<div class="row wrap" style="gap:6px">${slots.map((s) => `<button class="chip btnlike" data-s="${esc(s.start)}">${esc(s.label)}</button>`).join("")}</div>
        <div class="field"><label for="rs">Or a specific time (IST)</label><input id="rs" type="datetime-local" class="input" step="1800"></div>`,
      onOpen: (ov) => { $$("[data-s]", ov).forEach((x) => x.onclick = () => { $$("[data-s]", ov).forEach((y) => y.classList.remove("on")); x.classList.add("on"); pick = x.dataset.s; $("#rs", ov).value = ""; }); $("#rs", ov).oninput = (e) => { pick = e.target.value; $$("[data-s]", ov).forEach((y) => y.classList.remove("on")); }; },
      onConfirm: async () => {
        if (!pick) throw new Error("Choose a new time");
        try { await api("POST", `/api/meetings/${m.id}/reschedule`, { start: pick }); }
        catch (e) { throw new Error(e.data?.violations?.length ? e.data.violations.join(" · ") : e.message); }
        toast("Meeting rescheduled"); pageMeetings(main);
      } });
  });
  state.live = null;
}

// ------------------------------------------------------------------ Activity
async function pageActivity(main, r) {
  const tab = r.query.tab || "timeline";
  const f = { agent: r.query.agent || "", kind: r.query.kind || "", status: r.query.status || "" };
  main.innerHTML = page(head("Agent activity", "What each agent did, which tools it called, the decisions it made, and every approval, retry and error."),
    `<section class="card work"><div class="work-tabs" role="tablist">${[["timeline", "Timeline"], ["tasks", "Tasks"], ["agents", "Agents"]].map(([k, l]) => `<button role="tab" class="${tab === k ? "active" : ""}" data-tab="${k}">${l}</button>`).join("")}</div>
      <div class="work-head"><h3>${{ timeline: "Everything the agents did", tasks: "Task queue", agents: "Agents: volume, latency, success" }[tab] || ""}</h3></div><div id="act" style="padding:4px 16px 16px"></div></section>`);
  $$("[data-tab]").forEach((b) => b.onclick = () => location.hash = `#/activity?tab=${b.dataset.tab}`);
  const el = $("#act");
  const setQ = () => history.replaceState(null, "", `#/activity?${new URLSearchParams({ tab, ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) })}`);
  if (tab === "timeline") {
    const agents = Object.entries(state.meta?.agent_labels || {});
    const KINDS = [["", "Everything"], ["decision", "Decisions"], ["tool", "Tool calls"], ["transition", "State changes"], ["approval", "Approvals"], ["gate", "Blocked actions"], ["learning", "Learning"], ["retry", "Retries"], ["warning", "Warnings"], ["error", "Errors"], ["run", "Runs"]];
    let stats = []; try { stats = await api("GET", "/api/agents"); } catch { /* cards just won't show numbers */ }
    const byAgent = Object.fromEntries(stats.map((a) => [a.agent, a]));
    // one card per agent: how much it did and how often it succeeded; clicking one narrows the timeline to it
    el.innerHTML = `<div class="agent-cards" role="group" aria-label="Filter by agent">${[["", "All agents"], ...agents].map(([k, l]) => { const a = byAgent[k] || {}, s = a.succeeded || 0, fl = a.failed || 0, done = s + fl;
        return `<button class="agc ${f.agent === k ? "on" : ""}" data-ag="${k}" aria-pressed="${f.agent === k}"><span class="agc-l">${esc(l)}</span>${k ? `<span class="agc-n">${done}</span><span class="agc-bar" title="${done ? `${Math.round((100 * s) / done)}% succeeded` : "No runs yet"}"><i style="width:${done ? (100 * s) / done : 0}%"></i></span>` : `<span class="agc-n">${stats.reduce((t, a) => t + (a.succeeded || 0) + (a.failed || 0), 0)}</span><span class="agc-sub">tasks run</span>`}</button>`; }).join("")}</div>
      <div class="kind-chips" role="group" aria-label="Filter by event type">${KINDS.map(([k, l]) => `<button class="chip btnlike ${f.kind === k ? "on" : ""}" data-kd="${k}" aria-pressed="${f.kind === k}">${l}</button>`).join("")}</div>
      <div class="card"><div class="timeline" id="tl"></div><div class="card-body hide" id="more-wrap" style="text-align:center"><button class="btn sm" id="more">Load older</button></div></div>`;
    let last = null;
    // consecutive events about the same company fold into one group, so a company's run reads as one story
    const grouped = (rows) => { const out = []; for (const e of rows) { const g = out[out.length - 1]; if (g && e.company && g.company === e.company) g.items.push(e); else out.push({ company: e.company, items: [e] }); } return out; };
    const render = (rows) => grouped(rows).map((g) => g.items.length < 3 || !g.company ? g.items.map((e) => eventRow(e)).join("")
      : `<details class="tl-group" open><summary><b>${esc(g.company)}</b><span class="faint small">${plural(g.items.length, "event")} · ${relTime(g.items[g.items.length - 1].ts)} to ${relTime(g.items[0].ts)}</span></summary>${g.items.map((e) => eventRow(e)).join("")}</details>`).join("");
    const load = async (append) => {
      const p = new URLSearchParams({ limit: 60 }); if (f.agent) p.set("agent", f.agent); if (f.kind) p.set("kind", f.kind); if (append && last) p.set("before", last);
      const rows = await api("GET", `/api/activity?${p}`);
      if (rows.length) last = rows[rows.length - 1].id;
      const html = render(rows);
      if (append) $("#tl").insertAdjacentHTML("beforeend", html); else $("#tl").innerHTML = html || empty({ ic: "activity", title: "Nothing here", text: f.agent || f.kind ? "No events match these filters. Try another agent or type." : "Agent actions will appear here as they happen." });
      $("#more-wrap").classList.toggle("hide", rows.length < 60);
    };
    $$("[data-ag]", el).forEach((b) => b.onclick = () => { f.agent = b.dataset.ag; $$("[data-ag]", el).forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); }); setQ(); last = null; load(false); });
    $$("[data-kd]", el).forEach((b) => b.onclick = () => { f.kind = b.dataset.kd; $$("[data-kd]", el).forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); }); setQ(); last = null; load(false); });
    $("#more").onclick = (e) => withBusy(e.currentTarget, () => load(true));
    await load(false);
    state.live = async () => { if (window.scrollY < 200 && agentsBusy()) { last = null; await load(false); } };
  } else if (tab === "tasks") {
    el.innerHTML = `<div class="row" style="margin-bottom:14px"><select id="fs" class="select inline">${[["", "All statuses"], ["running", "Running"], ["queued", "Queued"], ["failed", "Failed"], ["cancelled", "Cancelled"], ["succeeded", "Succeeded"]].map(([k, l]) => `<option value="${k}" ${f.status === k ? "selected" : ""}>${l}</option>`).join("")}</select></div><div class="card"><div class="table-wrap" id="tt"></div></div>`;
    const load = async () => {
      const rows = await api("GET", `/api/tasks?limit=150${f.status ? `&status=${f.status}` : ""}`);
      $("#tt").innerHTML = rows.length ? `<table class="table"><thead><tr><th>#</th><th>Agent</th><th>Company</th><th>Status</th><th>Attempts</th><th>Result</th><th>Created</th><th></th></tr></thead><tbody>
        ${rows.map((t) => `<tr><td class="faint">${t.id}</td><td>${esc(agentLabel(t.agent))}</td><td>${t.company ? `<a class="link" href="#/company/${t.company_id}">${esc(t.company)}</a>` : "—"}</td><td>${taskPill(t.status)}</td><td>${t.attempts}/${t.max_attempts}</td>
          <td class="small" style="max-width:320px">${t.error ? `<span style="color:var(--red)">${esc(t.error)}</span>` : esc(t.summary || "")}</td><td class="faint small nowrap">${relTime(t.created_at)}</td>
          <td>${["failed", "cancelled"].includes(t.status) ? `<button class="btn sm" data-retry="${t.id}">${icon("refresh", "sm")}Retry</button>` : ""}</td></tr>`).join("")}</tbody></table>` : empty({ title: "No tasks", text: "Nothing matches this filter." });
      $$("[data-retry]").forEach((b) => b.onclick = () => withBusy(b, async () => { await api("POST", `/api/tasks/${b.dataset.retry}/retry`); toast("Retry queued"); load(); }));
    };
    $("#fs").onchange = (e) => { f.status = e.target.value; setQ(); load(); };
    await load();
    state.live = async () => { if (agentsBusy()) await load(); };
  } else {
    const rows = await api("GET", "/api/agents");
    el.innerHTML = `<div class="card"><div class="table-wrap"><table class="table"><thead><tr><th>Agent</th><th class="right">Succeeded</th><th class="right">Failed</th><th class="right col-opt">Running</th><th class="right col-opt">Queued</th><th class="right col-opt">Cancelled</th><th class="right" title="Median time per task">Latency p50</th><th class="right" title="90th percentile time per task">p90</th><th>Success rate</th></tr></thead><tbody>
      ${rows.map((a) => { const s = a.succeeded || 0, fl = a.failed || 0; return `<tr><td class="primary-cell nowrap"><a href="#/activity?tab=timeline&agent=${a.agent}">${esc(a.label)}</a></td><td class="right">${s}</td><td class="right" ${fl ? 'style="color:var(--red)"' : ""}>${fl}</td><td class="right col-opt">${a.running || 0}</td><td class="right col-opt">${a.queued || 0}</td><td class="right col-opt">${a.cancelled || 0}</td><td class="right nowrap">${fmtMs(a.p50_ms)}</td><td class="right nowrap faint">${fmtMs(a.p90_ms)}</td><td>${s + fl ? scoreCell(100 * s / (s + fl)) : "—"}</td></tr>`; }).join("") || `<tr><td colspan="9">${empty({ title: "No agent runs yet" })}</td></tr>`}</tbody></table></div></div>`;
    state.live = null;
  }
}

// ------------------------------------------------------------------ Learning
// A row of steps on one line (same look as the Overview outreach strip), each with a one-line explanation on hover.
function flowStrip(title, sub, steps) {
  return `<div class="reach loop-strip" role="group" aria-label="${esc(title)}"><div class="reach-head"><span class="k">${esc(title)}</span><span class="small faint">${esc(sub)}</span></div>
    <ol class="reach-steps">${steps.map(([label, n, hint]) => `<li><span class="flow-step" title="${esc(hint || "")}"><b>${n}</b><span>${esc(label)}</span>${hint ? `<em>${esc(hint)}</em>` : ""}</span></li>`).join("")}</ol></div>`;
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

// Learning: pick a waiting first email and switch preferences on or off; the email shows exactly what they change.
async function learnPreview(box, prefs) {
  if (!box) return;
  const usable = prefs.filter((p) => p.status !== "removed");
  if (!usable.length) { box.innerHTML = `<p class="muted small" style="margin:0">Add or learn a preference, then preview here what it would change in a real draft.</p>`; return; }
  let drafts = [];
  try { drafts = (await api("GET", "/api/drafts?status=draft")).filter((x) => x.kind === "initial"); } catch { /* shown below */ }
  if (!drafts.length) { box.innerHTML = `<p class="muted small" style="margin:0">No first emails are waiting right now. The preview uses a real draft, so it appears once the agent writes one.</p>`; return; }
  const on = new Set(usable.filter((p) => p.status !== "disabled").map((p) => p.id));
  box.innerHTML = `<div class="field"><label for="lp-d">Draft</label><select id="lp-d" class="select">${drafts.slice(0, 40).map((x) => `<option value="${x.id}">${esc(x.company.name)}: ${esc(x.subject)}</option>`).join("")}</select></div>
    <div class="lp-toggles" role="group" aria-label="Preferences to apply">${usable.map((p) => `<button class="chip btnlike ${on.has(p.id) ? "on" : ""}" data-lp="${p.id}" aria-pressed="${on.has(p.id)}">${esc(p.label)}: ${esc(p.kind === "max_words" ? `≤ ${p.value} words` : p.value)}</button>`).join("")}</div>
    <div id="lp-out" class="lp-out" aria-live="polite"></div>`;
  let seq = 0;
  const run = async () => {
    const mine = ++seq, out = $("#lp-out", box);
    try {
      const r = await api("POST", "/api/learning/preview", { draft_id: +$("#lp-d", box).value, pref_ids: [...on] });
      if (mine !== seq) return;
      const changed = r.after.trim() !== r.before.trim() || r.subject_after !== r.subject_before;
      out.innerHTML = `<div class="lp-meta"><span>${changed ? `<b>${r.words_before} → ${r.words_after}</b> words` : "<b>No change</b> to this draft"}</span>${r.applied.map((a) => `<span class="chip on">${esc(a)}</span>`).join("")}</div>
        ${r.subject_after !== r.subject_before ? `<div class="lp-subj small"><span class="faint">Subject</span> ${wordDiff(r.subject_before, r.subject_after)}</div>` : ""}
        <div class="diff-body lp-body">${changed ? wordDiff(r.before, r.after) : esc(r.before)}</div>
        <div class="diff-key small"><span><del>removed by a preference</del></span><span><ins>added by a preference</ins></span></div>`;
    } catch (e) { if (mine === seq) out.innerHTML = `<p class="error-text small">${esc(e.message)}</p>`; }
  };
  $("#lp-d", box).onchange = run;
  $$("[data-lp]", box).forEach((b) => b.onclick = () => { const id = +b.dataset.lp; on.has(id) ? on.delete(id) : on.add(id); b.classList.toggle("on", on.has(id)); b.setAttribute("aria-pressed", on.has(id)); run(); });
  run();
}

async function pageLearning(main) {
  const d = await api("GET", "/api/learning");
  const st = d.stats;
  const need = d.min_support, prefs = d.preferences;
  const active = prefs.filter((p) => p.status === "active").length, candidates = prefs.filter((p) => p.status === "candidate").length;
  const companyOf = Object.fromEntries(d.history.map((h) => [h.id, h.company]));
  // the loop the page is about: your approvals → your edits → patterns → rules
  const loop = flowStrip("How the agent learns", `An edit becomes a rule after you make it ${need} times, so one-off changes never stick`, [
    ["Drafts you approved", st.approved, "Every approved first email is compared with the agent's version"],
    ["Edited before approving", st.edited, "The edits are where the agent learns"],
    ["Patterns spotted", st.observations, "Changes the agent could describe, like a removed phrase"],
    ["Rules in use", active, candidates ? `${plural(candidates, "candidate")} waiting for one more matching edit` : "Applied to every new first email"]]);
  const dots = (p) => p.status === "active" ? `<span class="pdots done" aria-label="Active rule">${"<i></i>".repeat(need)}</span>`
    : `<span class="pdots" aria-label="${p.support} of ${need} matching edits">${Array.from({ length: need }, (_, k) => `<i class="${k < p.support ? "on" : ""}"></i>`).join("")}</span>`;
  const stateLine = (p) => p.status === "active" ? (p.source === "manual" ? "Added by you · applied to every new first email" : "Active · applied to every new first email")
    : p.status === "candidate" ? `${need - p.support === 1 ? "One more edit like this" : `${need - p.support} more edits like this`} and it becomes a rule` : "Switched off · not applied";
  const prefCard = (p) => `<div class="pref ${p.status}" data-pref="${p.id}">
      <div class="pref-top"><span class="pref-kind">${esc(p.label)}</span>${dots(p)}</div>
      <div class="pref-val">${esc(p.kind === "max_words" ? `Keep emails under ${p.value} words` : p.kind === "subject_case" ? "Lowercase subject lines" : `“${p.value}”`)}</div>
      <div class="pref-state">${stateLine(p)}</div>
      ${p.evidence?.draft_ids?.length ? `<div class="pref-ev small faint">Seen in: ${p.evidence.draft_ids.map((id) => esc(companyOf[id] || `draft #${id}`)).join(", ")}</div>` : p.source === "manual" ? '<div class="pref-ev small faint">Added manually</div>' : ""}
      <div class="pref-act"><button class="btn sm ghost icon" data-edit="${p.id}" aria-label="Edit">${icon("edit", "sm")}</button>
        ${p.status === "disabled" ? `<button class="btn sm" data-st="${p.id}" data-v="active">Switch on</button>` : `<button class="btn sm" data-st="${p.id}" data-v="disabled">Switch off</button>`}
        <button class="btn sm ghost icon danger" data-del="${p.id}" aria-label="Remove">${icon("trash", "sm")}</button></div></div>`;
  main.innerHTML = page(head("Learning & memory", "What the agent has learned from the edits you make before approving.",
    `<button class="btn" id="add-pref">${icon("plus")}Add preference</button><button class="btn danger" id="reset">Reset memory</button>`),
    `<div class="card">${loop}</div>
    <div class="learn-grid">
      <section class="card" aria-label="Preferences"><div class="card-head"><h3>What it remembers</h3><span class="meta">${plural(prefs.length, "preference")}</span></div>
        ${prefs.length ? `<div class="pref-list">${prefs.map(prefCard).join("")}</div>`
          : empty({ ic: "memory", title: "Nothing learned yet", text: `Edit drafts before approving them. When you make the same kind of change ${need} times (shorter emails, a different greeting, a removed sentence) it becomes a rule here. Or add one yourself.` })}</section>
      <section class="card" aria-label="Try it on a draft"><div class="card-head"><h3>Try it on a draft</h3><span class="meta">Preview only · nothing is saved</span></div>
        <div class="card-body" id="lp"></div></section>
    </div>
    <div class="card" style="margin-top:16px"><div class="card-head"><h3>Your recent edits</h3><span class="meta">Latest approvals</span></div>
      <div class="list">${d.history.map((h, i) => `<div class="list-item" style="display:block"><div class="row between"><div><b>${esc(h.company)}</b> <span class="faint small">· ${relTime(h.approved_at)}</span></div>
        <div class="row">${h.edited ? `<span class="small muted">${h.words_before} → ${h.words_after} words</span><button class="btn sm" data-diff="${i}" aria-expanded="false">Show changes</button>` : '<span class="pill plain">Approved unchanged</span>'}</div></div>
        ${h.observations.length ? `<div class="row wrap" style="margin-top:8px;gap:6px">${h.observations.map((o) => `<span class="chip" title="${esc(o.value)}">${esc(d.kinds[o.kind] || o.kind)}${o.kind === "max_words" ? `: ${esc(o.value)} words` : o.kind === "avoid_phrase" ? `: “${esc(o.value)}”` : ""}</span>`).join("")}</div>` : ""}
        <div class="diff hide" id="diff-${i}"><div class="diff-key small"><span><del>removed</del></span><span><ins>added</ins></span></div><div class="diff-body">${h.edited ? wordDiff(h.original_body, h.body) : ""}</div></div></div>`).join("") || '<div class="card-body muted">No approved drafts yet.</div>'}</div></div>`);
  $$("[data-diff]").forEach((b) => b.onclick = () => { const open = $(`#diff-${b.dataset.diff}`).classList.toggle("hide") === false; b.setAttribute("aria-expanded", open); b.textContent = open ? "Hide changes" : "Show changes"; });
  learnPreview($("#lp"), prefs);
  const setPref = (pid, status) => api("PUT", `/api/preferences/${pid}`, { status });
  $$("[data-st]").forEach((b) => b.onclick = () => withBusy(b, async () => {
    const pid = b.dataset.st, v = b.dataset.v, back = v === "active" ? "disabled" : "active";
    await setPref(pid, v); pageLearning(main);
    toast(v === "active" ? "Preference switched on" : "Preference switched off", "ok",
      { label: "Undo", undo: async () => { await setPref(pid, back); toast(back === "active" ? "Switched back on" : "Switched back off"); pageLearning(main); } });
  }));
  $$("[data-del]").forEach((b) => b.onclick = () => modal({ title: "Remove this preference?", desc: "The agent stops applying it and won't re-learn it from past edits. You can undo this right after.", danger: true, confirm: "Remove",
    onConfirm: async () => {
      const pid = +b.dataset.del, was = d.preferences.find((x) => x.id === pid)?.status === "disabled" ? "disabled" : "active";
      await api("DELETE", `/api/preferences/${pid}`); pageLearning(main);
      toast("Preference removed", "ok", { label: "Undo", undo: async () => { await setPref(pid, was); toast("Preference restored"); pageLearning(main); } });
    } }));
  $$("[data-edit]").forEach((b) => b.onclick = () => {
    const p = d.preferences.find((x) => x.id === +b.dataset.edit);
    modal({ title: `Correct: ${p.label}`, desc: "Your correction replaces what the agent inferred.", confirm: "Save",
      body: `<div class="field"><label for="pv">${p.kind === "max_words" ? "Maximum words" : "Value"}</label>${p.kind === "sign_off" ? `<textarea id="pv" class="textarea" rows="3">${esc(p.value)}</textarea>` : `<input id="pv" class="input" value="${esc(p.value)}">`}<span class="hint">Use {first} for the recipient's first name and {sender} for your name.</span></div>`,
      onConfirm: async (ov) => { await api("PUT", `/api/preferences/${p.id}`, { value: $("#pv", ov).value }); toast("Preference updated"); pageLearning(main); } });
  });
  $("#add-pref").onclick = () => modal({ title: "Add a preference", desc: "Manual preferences are active immediately.", confirm: "Add",
    body: `<div class="field"><label for="pk">Type</label><select id="pk" class="select">${[["greeting", "Greeting (e.g. Hey {first},)"], ["sign_off", "Sign-off"], ["cta", "Call to action"], ["max_words", "Maximum words"], ["avoid_phrase", "Phrase to avoid"], ["subject_case", "Lowercase subjects (value: lowercase)"]].map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select></div>
      <div class="field"><label for="pv2">Value</label><input id="pv2" class="input"></div>`,
    onConfirm: async (ov) => { await api("POST", "/api/preferences", { kind: $("#pk", ov).value, value: $("#pv2", ov).value }); toast("Preference added"); pageLearning(main); } });
  $("#reset").onclick = () => modal({ title: "Reset learning memory?", desc: "Deletes every learned and manual preference and all edit observations. Drafts and sent emails are not affected. This can't be undone.", danger: true, confirm: "Reset memory",
    onConfirm: async () => { await api("POST", "/api/learning/reset"); toast("Memory reset"); pageLearning(main); } });
  state.live = null;
}

// ------------------------------------------------------------------ Integrations
async function pageIntegrations(main) {
  const d = await api("GET", "/api/integrations");
  const tone = { connected: ["green", "Connected"], simulated: ["blue", "Simulated"], local_only: ["", "Local only"], not_configured: ["", "Not configured"], disabled: ["amber", "Disabled"] };
  main.innerHTML = page(head("Integrations", "Which services the agent is using right now. Anything not connected runs in a clearly labelled demo or local mode — never presented as a real external action."),
    `<div class="notice info" style="margin-bottom:16px">${icon("shield")}<div>Credentials are read from environment variables (or a <span class="mono">.env</span> file) on the server. They are never sent to the browser. Restart the server after changing them.</div></div>
    <div class="int-grid">${(() => { const live = d.items.filter((it) => it.status === "connected").length, sim = d.items.filter((it) => it.status === "simulated").length;
      return `<div class="int-sum int-card"><div class="int-ring" style="--p:${(100 * live) / d.items.length}"><b>${live}</b><span>of ${d.items.length}</span></div>
        <div><div class="int-sum-t">${live} of ${d.items.length} services connected live</div><div class="small muted">${sim ? `${sim} run in a labelled simulated mode, ` : ""}${d.items.length - live - sim} not connected. Nothing simulated is ever shown as a real external action.</div></div></div>`; })()}${d.items.map((it) => `<article class="int-card s-${it.status}"><header><b>${esc(it.name)}</b><span class="pill ${tone[it.status]?.[0] || ""}">${tone[it.status]?.[1] || it.status}</span></header>
      <p class="int-purpose">${esc(it.purpose)}</p><div class="int-mode small"><span class="faint">Now:</span> ${esc(it.mode)}</div>
      <p class="small muted int-note">${esc(it.note)}</p>${it.failure ? `<div class="notice error">${icon("alert")}<div>Last failure ${relTime(it.failure.at)}: ${esc(it.failure.detail)}</div></div>` : ""}
      ${it.env.length ? `<footer>${it.env.map((e) => `<span class="chip mono">${esc(e)}</span>`).join("")}</footer>` : ""}</article>`).join("")}</div>
    <div class="card" style="margin-top:16px"><div class="card-head"><h3>Recent errors</h3></div><div class="timeline">${d.recent_errors.map((e) => eventRow({ ...e, kind: "error" }, { showCompany: false })).join("") || '<div class="card-body muted small">No errors recorded.</div>'}</div></div>`);
  state.live = null;
}

// ------------------------------------------------------------------ Settings
async function pageSettings(main) {
  const s = await api("GET", "/api/settings");
  const rubric = JSON.parse(JSON.stringify(s.rubric));
  const cats = s.signal_categories;
  // Live impact: a bar of how the weight is shared, and what this draft rubric would decide for the companies
  // already researched (rules engine, nothing saved). Redrawn as you type; the server call waits for a pause.
  let impactTimer = null, impactSeq = 0;
  const impact = () => {
    const box = $("#rb-impact"); if (!box) return;
    const crit = rubric.criteria.filter((c) => +c.weight > 0), total = crit.reduce((a, c) => a + +c.weight, 0) || 1;
    // One row per criterion, in the table's order: name, a bar on a shared baseline, and its share in plain text.
    // The heaviest criterion is green, the lightest blue, the rest neutral grey (dataviz: emphasise, grey the rest);
    // a "Highest" / "Lowest" tag says it in words too, so colour is never the only cue. Ties share the tag; if every
    // weight is equal nothing is highlighted. Bars glide to their new length when a weight changes (settleMotion).
    const share = (c) => Math.round((100 * c.weight) / total), shares = crit.map(share), top = Math.max(1, ...shares);
    const hi = Math.max(...shares), lo = Math.min(...shares), spread = hi !== lo;
    const bar = `<div class="wbars" role="list" aria-label="How the score is shared between criteria">${crit.map((c) => { const s = share(c), k = spread && s === hi ? "hi" : spread && s === lo ? "lo" : "";
        return `<div class="wrow ${k}" role="listitem" title="${esc(c.label)}: ${s}% of the score${c.required ? " · required" : ""}${k === "hi" ? " · highest weight" : k === "lo" ? " · lowest weight" : ""}">
        <span class="wname">${esc(c.label)}${c.required ? '<em>required</em>' : ""}</span>
        <span class="wtrack" aria-hidden="true" data-k="w-${esc(c.id)}" style="--v:${((100 * s) / top).toFixed(1)}"><i class="w-fill"></i></span>
        <span class="wpct">${k ? `<span class="wtag">${k === "hi" ? "Highest" : "Lowest"}</span>` : ""}<b>${s}%</b></span></div>`; }).join("")}</div>`;
    const prev = $(".rb-verdict", box)?.outerHTML || `<div class="rb-verdict"><span class="faint small">Working out what this rubric would decide…</span></div>`;
    box.innerHTML = bar + prev;
    clearTimeout(impactTimer);
    impactTimer = setTimeout(async () => {
      const seq = ++impactSeq;
      const draft = { ...rubric, threshold: +$("#thr").value, review_unknown_share: +$("#unk").value };
      let out = "";
      try {
        const p = await api("POST", "/api/settings/rubric/preview", { rubric: draft });
        const diff = p.qualified - p.current_qualified;
        out = `<div class="rb-verdict"><div class="rb-big"><b>${p.qualified}</b> of ${p.researched} researched companies would qualify
            <span class="rb-delta ${diff > 0 ? "up" : diff < 0 ? "down" : ""}">${diff === 0 ? "same as now" : `${diff > 0 ? "+" : ""}${diff} vs now (${p.current_qualified})`}</span></div>
          <div class="small muted">${p.needs_review} would go to review · ${p.disqualified} not a fit${p.changes ? ` · ${plural(p.changes, "company")} would change decision` : ""}. Estimated with the rules engine; nothing is saved until you press Save.</div>
          ${p.examples.length ? `<div class="rb-ex">${p.examples.map((x) => `<a href="#/company/${x.id}">${esc(x.name)} <span class="faint">${esc({ qualified: "Qualified", disqualified: "Not a fit", needs_review: "Review" }[x.from])} → </span><b>${esc({ qualified: "Qualified", disqualified: "Not a fit", needs_review: "Review" }[x.to])}</b></a>`).join("")}</div>` : ""}</div>`;
      } catch (err) { out = `<div class="rb-verdict"><span class="error-text small">${esc(err.message)}</span></div>`; }
      if (seq === impactSeq && $(".rb-verdict", box)) $(".rb-verdict", box).outerHTML = out;
    }, 300);
  };
  main.innerHTML = page(head("Settings", "Tune the ICP rubric, your sender name and the scheduling rules the agent must follow."),
    `<div class="card"><div class="card-head"><h3>ICP rubric</h3><div class="actions"><button class="btn sm" id="rb-reset">Reset to default</button></div></div><div class="card-body">
      <div class="form-row" style="max-width:520px"><div class="field"><label for="thr">Qualify at score ≥</label><input id="thr" class="input" type="number" min="0" max="100" value="${rubric.threshold}"></div>
        <div class="field"><label for="unk">Send to review when unknown weight ≥</label><input id="unk" class="input" type="number" min="0" max="1" step="0.05" value="${rubric.review_unknown_share ?? 0.4}"></div></div>
      <div id="rb-impact" class="rb-impact" aria-live="polite"></div>
      <div id="crit" style="margin-top:16px"></div><button class="btn sm" id="add-crit" style="margin-top:10px">${icon("plus", "sm")}Add criterion</button>
      <div class="hint" style="margin-top:12px">Each criterion is scored from the evidence categories you tick. "Required" criteria that are clearly not met disqualify a company regardless of score. Re-qualify a company to apply changes.</div>
      <div class="row" style="margin-top:16px"><button class="btn primary" id="rb-save">Save rubric</button><span class="error-text" id="rb-err"></span></div></div></div>
    <div class="grid-3 fit" style="margin-top:16px">
      <div class="card"><div class="card-head"><h3>Sender</h3></div><div class="card-body"><div class="field"><label for="sn">Name used in sign-offs</label><input id="sn" class="input" value="${esc(s.sender_name)}"></div><button class="btn" style="margin-top:12px" data-save="sender">Save</button></div></div>
      <div class="card"><div class="card-head"><h3>Scheduling</h3></div><div class="card-body" style="display:grid;gap:10px">
        <div class="field"><label for="buf">Minimum gap between meetings (min)</label><input id="buf" class="input" type="number" min="0" max="120" value="${s.scheduling.buffer_minutes}"></div>
        <div class="field"><label for="lead">Minimum notice (hours)</label><input id="lead" class="input" type="number" min="0" max="72" value="${s.scheduling.min_lead_hours}"></div>
        <div class="field"><label for="hz">Look ahead (days)</label><input id="hz" class="input" type="number" min="1" max="60" value="${s.scheduling.horizon_days}"></div>
        <p class="hint">30-minute meetings, weekdays, 10:00–18:00 IST are fixed rules.</p><button class="btn" data-save="sched">Save</button></div></div>
      <div class="card"><div class="card-head"><h3>Follow-ups</h3></div><div class="card-body" style="display:grid;gap:10px">
        <div class="field"><label for="fud">Follow up after (business days)</label><input id="fud" class="input" type="number" min="1" max="30" value="${s.follow_ups.business_days}"></div>
        <div class="field"><label for="fum">Maximum follow-ups</label><input id="fum" class="input" type="number" min="0" max="5" value="${s.follow_ups.max_follow_ups}"></div><button class="btn" data-save="fu">Save</button></div></div>
    </div>`);
  const renderCrit = () => {
    $("#crit").innerHTML = `<div class="table-wrap"><table class="table"><thead><tr><th style="min-width:220px">Criterion</th><th style="width:90px">Weight</th><th style="width:90px">Required</th><th>Evidence categories</th><th></th></tr></thead><tbody>
      ${rubric.criteria.map((c, i) => `<tr><td><input class="input" data-i="${i}" data-k="label" value="${esc(c.label)}" aria-label="Label">${c.stages ? `<input class="input" style="margin-top:6px" data-i="${i}" data-k="stages" value="${esc(c.stages.join(", "))}" aria-label="Target stages" title="Target funding stages">` : ""}</td>
        <td><input class="input" type="number" min="0" data-i="${i}" data-k="weight" value="${c.weight}" aria-label="Weight"></td>
        <td><label class="check"><input type="checkbox" data-i="${i}" data-k="required" ${c.required ? "checked" : ""}>Yes</label></td>
        <td><div class="row wrap" style="gap:4px">${(c.signals || []).filter((k) => cats[k]).map((k) => `<button class="chip btnlike on" data-i="${i}" data-sig="${k}" title="Remove">${esc(cats[k])} <span aria-hidden="true">×</span></button>`).join("")}
          ${c.stages ? '<span class="faint small">Uses the funding stage found by research</span>' : `<button class="chip btnlike add" data-i="${i}" data-add-sig>${icon("plus", "sm")}Add signal</button>`}</div></td>
        <td><button class="btn sm ghost icon" data-rm="${i}" aria-label="Remove criterion">${icon("trash", "sm")}</button></td></tr>`).join("")}</tbody></table></div>`;
    $$("#crit input[data-k]").forEach((inp) => inp.oninput = inp.onchange = () => {
      const c = rubric.criteria[+inp.dataset.i], k = inp.dataset.k;
      c[k] = k === "weight" ? +inp.value : k === "required" ? inp.checked : k === "stages" ? inp.value.split(",").map((x) => x.trim()).filter(Boolean) : inp.value;
      impact();
    });
    impact();
    $$("#crit [data-sig]").forEach((b) => b.onclick = () => { const c = rubric.criteria[+b.dataset.i]; c.signals = c.signals || []; const k = b.dataset.sig; c.signals = c.signals.includes(k) ? c.signals.filter((x) => x !== k) : [...c.signals, k]; renderCrit(); });
    $$("#crit [data-add-sig]").forEach((b) => b.onclick = () => {
      const c = rubric.criteria[+b.dataset.i]; c.signals = c.signals || [];
      const free = Object.entries(cats).filter(([k]) => k !== "product" && !c.signals.includes(k));
      openMenu(b, [{ hint: "Evidence that supports this criterion" }, ...free.map(([k, l]) => ({ label: l, onClick: () => { c.signals.push(k); renderCrit(); } }))]);
    });
    $$("#crit [data-rm]").forEach((b) => b.onclick = () => { rubric.criteria.splice(+b.dataset.rm, 1); renderCrit(); });
  };
  $("#thr").oninput = $("#unk").oninput = () => impact();
  renderCrit();
  $("#add-crit").onclick = () => { rubric.criteria.push({ id: `custom_${Date.now() % 100000}`, label: "New criterion", weight: 10, required: false, signals: [] }); renderCrit(); };
  $("#rb-save").onclick = (e) => withBusy(e.currentTarget, async () => {
    rubric.threshold = +$("#thr").value; rubric.review_unknown_share = +$("#unk").value; $("#rb-err").textContent = "";
    try { await api("PUT", "/api/settings", { rubric }); toast("Rubric saved — re-qualify companies to apply it"); }
    catch (err) { $("#rb-err").textContent = err.message; throw err; }
  });
  $("#rb-reset").onclick = () => modal({ title: "Reset the rubric to Sprinto's default?", confirm: "Reset", danger: true, onConfirm: async () => { await api("POST", "/api/settings/rubric/reset"); toast("Rubric reset"); pageSettings(main); } });
  $$("[data-save]").forEach((b) => b.onclick = () => withBusy(b, async () => {
    const k = b.dataset.save;
    const body = k === "sender" ? { sender_name: $("#sn").value } : k === "sched" ? { scheduling: { buffer_minutes: +$("#buf").value, min_lead_hours: +$("#lead").value, horizon_days: +$("#hz").value } }
      : { follow_ups: { business_days: +$("#fud").value, max_follow_ups: +$("#fum").value } };
    await api("PUT", "/api/settings", body); toast("Saved");
  }));
  state.live = null;
}

// ------------------------------------------------------------------ boot
const PAGES = { overview: pageOverview, discovery: pageDiscovery, pipeline: pagePipeline, company: pageCompany, approvals: pageApprovals, inbox: pageInbox, meetings: pageMeetings, activity: pageActivity, learning: pageLearning, integrations: pageIntegrations, settings: pageSettings };
window.addEventListener("hashchange", route);
window.addEventListener("beforeunload", (e) => { if (state.dirty) { e.preventDefault(); e.returnValue = ""; } });
(async () => { syncDrawerMode(); await refreshMeta(); await route(); })();
