/* Shared pieces used by more than one page: the side panel, the agent's states, and the checks on a waiting email. */
"use strict";

// ---- Side panel: opens beside the list so you keep your place. Esc or a click outside closes it and focus returns.
let openPanel = null;
function closePanel(returnFocus = true) {
  if (!openPanel) return;
  const p = openPanel; openPanel = null;
  document.removeEventListener("keydown", p.onKey);
  p.el.classList.remove("in"); p.scrim.classList.remove("in");
  setTimeout(() => { p.el.remove(); p.scrim.remove(); }, reducedMotion() ? 0 : 200);
  p.onClose?.();
  if (returnFocus && p.back?.isConnected) p.back.focus({ preventScroll: true });
}
function sidePanel({ title, sub = "", body = "", foot = "", onOpen, onClose, scrim: dim = false }) {
  const back = openPanel ? openPanel.back : document.activeElement, fresh = !openPanel;
  if (openPanel) { openPanel.el.remove(); openPanel.scrim.remove(); document.removeEventListener("keydown", openPanel.onKey); openPanel = null; }
  const el = document.createElement("aside"), scrim = document.createElement("div");
  scrim.className = `panel-scrim${dim ? " dim" : ""}`;
  el.className = "side-panel"; el.setAttribute("role", "dialog"); el.setAttribute("aria-label", title.replace(/<[^>]+>/g, "")); el.tabIndex = -1;
  el.innerHTML = `<header class="sp-head"><div class="grow"><h2>${title}</h2>${sub ? `<p class="sp-sub">${sub}</p>` : ""}</div><button class="btn ghost icon" type="button" data-close aria-label="Close">${icon("x")}</button></header>
    <div class="sp-body">${body}</div>${foot ? `<footer class="sp-foot">${foot}</footer>` : ""}`;
  document.body.append(scrim, el);
  const onKey = (e) => { if (e.key === "Escape" && !$(".overlay") && !$(".menu") && !$(".wk-pop")) { e.preventDefault(); closePanel(); } };
  document.addEventListener("keydown", onKey);
  scrim.onclick = () => closePanel(); $("[data-close]", el).onclick = () => closePanel();
  openPanel = { el, scrim, onKey, onClose, back };
  if (fresh && !reducedMotion()) { void el.offsetWidth; }
  el.classList.add("in"); scrim.classList.add("in");
  onOpen?.(el); el.focus({ preventScroll: true });
  return el;
}
addEventListener("hashchange", () => closePanel(false));

// ---- One language for the agent, on every page. Only "working" moves: three drops that fuse into a tick when done.
const AGENT_WORD = { needs: "Needs you", working: "Working", done: "Done", failed: "Failed", quiet: "No news", idle: "Idle" };
const agentMark = (st) => st === "working" ? '<span class="am am-working" aria-hidden="true"><i></i><i></i><i></i></span>'
  : st === "done" ? `<span class="am am-done" aria-hidden="true">${icon("check", "sm")}</span>` : `<span class="am am-${st}" aria-hidden="true"></span>`;
const agentState = (st, words = "") => `<span class="agent-state as-${st}">${agentMark(st)}<span>${words || AGENT_WORD[st]}</span></span>`;

// ---- Checks on a waiting email. The server decides (draft_checks.py); the screen turns each finding into one fix.
const CHECK_SHORT = { times: "Times passed", private: "Names a private event", name: "Wrong company name", address: "Address not confirmed", rule: "Breaks a rule", length: "Too long", claims: "Makes a promise" };
const firstStop = (checks) => (checks || []).find((k) => k.level !== "warn"); // what stands between you and sending
const noteStop = (id) => api("POST", `/api/drafts/${id}/stopped`).catch(() => {}); // Send was pressed and refused: it counts as a stop
const checkList = (checks) => (checks || []).length ? `<ul class="checks" aria-label="Checks on this email">${checks.map((k, i) => `<li class="ck ck-${k.level}">${icon(k.level === "warn" ? "info" : "alert", "sm")}
    <div class="grow"><b>${esc(k.title)}</b>${k.detail ? `<span>${esc(k.detail)}</span>` : ""}</div>${k.fix ? `<button class="btn sm" type="button" data-fix="${i}">${esc(k.fix.label)}</button>` : ""}</li>`).join("")}</ul>` : "";
// `d` needs id, company, contact (or contact_id). `before` saves unsaved edits, `after` redraws. Fixing never sends.
// Send was pressed on an email that fails a check. Times that have passed are replaced at once, and the person reads the
// new ones before pressing Send again: nothing goes out that nobody has seen. Anything else needs their own decision.
let newTimes = null; // the email whose times were just replaced, so the page can point at them
// An answer whose offered times have passed gets new ones as it is opened. The person reads the text that will go out,
// and one click sends it. A time already agreed with the prospect is never changed without asking.
async function withFreshTimes(x) {
  if (!x || x.status !== "draft" || x.meeting_id || !(x.checks || []).some((k) => k.fix?.kind === "times")) return x;
  try { const now = await api("POST", `/api/drafts/${x.id}/fix`, { kind: "times" }); newTimes = x.id; return { ...x, ...now }; }
  catch { return x; } // the check stays on the page and says what is wrong
}
async function handleStop(d, stop, after) {
  await noteStop(d.id);
  if (stop.fix?.kind !== "times") return false;
  await api("POST", `/api/drafts/${d.id}/fix`, { kind: "times" });
  newTimes = d.id;
  toast("Some times were no longer free, so I put in new ones. Check them, then press send again.");
  await after?.();
  return true;
}
async function runFix(d, k, { before, after } = {}) {
  const kind = k.fix?.kind, ct = d.contact || {};
  if (kind === "contact") return addContactModal(d.company, after);
  if (kind === "address") return modal({ title: "Is this the right address?", ic: "mail", confirm: "Yes, it's right", cancel: "Not sure",
    desc: `<b>${esc(ct.email || "")}</b> for ${esc(ct.name || "this contact")} at ${esc(d.company.name)}. Nobody has verified it. If it is wrong, the email bounces, and bounces make your later emails more likely to land in spam.`,
    onConfirm: async () => { await before?.(); await api("POST", `/api/contacts/${ct.id || d.contact_id}/confirm-address`); toast("Address confirmed by you. Read the email, then send."); await after?.(); } });
  await before?.();
  await api("POST", `/api/drafts/${d.id}/fix`, { kind });
  toast({ times: "New free times added. Read it, then send.", private: "Private event removed. Read it, then send.", name: "Company name corrected. Read it, then send.", rule: "Rule applied. Read it, then send.", length: "Shortened. Read it, then send.", claims: "Taken out. Read it, then send." }[kind] || "Fixed. Read it, then send.");
  await after?.();
}
