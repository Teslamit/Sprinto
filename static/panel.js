/* One company beside the Pipeline board, the panel that books a call, and moving a call on the Meetings calendar. */
"use strict";

const firstName = (n) => (n || "").trim().split(/\s+/)[0] || "";
const AFTER_CONTACT = ["sent", "replied", "meeting_pending", "meeting_booked", "nurture", "follow_up_due"];
const srcLink = (url, words) => url ? `<a class="src" href="${esc(url)}" target="_blank" rel="noopener">${esc(words || pagePath(url))}</a>` : `<span class="src">${esc(words || "")}</span>`;
const icpLine = (q) => +((q?.rationale || "").match(/(\d+) threshold/) || [])[1] || +state.meta?.icp_threshold || 65;

// The one thing to do next. Everything else lives in "Move to…" and the menu.
function mainActionHtml(d) {
  const c = d.company, dr = d.drafts.find((x) => x.status === "draft" || x.status === "approved"), b = (act, label, ic) => `<button class="btn primary" type="button" data-act="${act}">${icon(ic)}${esc(label)}</button>`;
  if (dr) return `<a class="btn primary" href="#/approvals?draft=${dr.id}">${icon("mailcheck")}${dr.status === "approved" ? "Send approved email" : dr.kind === "reply" ? "Review answer" : dr.kind === "follow_up" ? "Review follow-up" : "Review email"}</a>`;
  switch (c.status) {
    case "failed": case "cancelled": return b("resume", `Retry ${agentLabel(c.failed_stage || "research").toLowerCase()}`, "refresh");
    case "needs_review": return b("qualify", "Mark as a fit", "check");
    case "qualified": return b("find-contact", "Find contact", "search");
    case "contact_missing": return b("add-contact", "Add contact", "plus");
    case "follow_up_due": case "nurture": return b("follow-up", "Draft follow-up", "edit");
    case "meeting_booked": return `<a class="btn primary" href="#/meetings">${icon("calendar")}See the call</a>`;
    case "sent": case "replied": case "meeting_pending": return `<a class="btn primary" href="#/inbox?c=${c.id}">${icon("inbox")}Open conversation</a>`;
    default: return "";
  }
}
function stageLine(c) {
  const p = pathState(c), stuck = ["blocked", "failed", "you"].includes(p.mode), stop = p.mode.startsWith("stopped");
  return `<div class="stage-line m-${p.mode}" role="img" aria-label="Stage ${p.i + 1} of ${PATH_STAGES.length}: ${esc(PATH_STAGES[p.i])}. ${esc(p.note)}">${PATH_STAGES.map((s, i) => `<span class="${p.mode === "done" || i < p.i ? "done" : i === p.i ? `here${stuck ? " wait" : stop ? " stop" : ""}` : ""}">${s}</span>`).join("")}</div>`;
}
const companyAlerts = (c) => `${c.status === "failed" && c.last_error ? `<div class="notice error">${icon("alert", "sm")}<div><b>${esc(agentLabel(c.failed_stage))} failed.</b> ${esc(c.last_error)}</div></div>` : ""}${c.opted_out ? `<div class="notice warn">${icon("shield", "sm")}<div>They opted out. Emails, follow-ups and calls are blocked.</div></div>` : ""}`;

// Three lines, each with its source: what they do, why now, and what happens next.
function summaryHtml(d) {
  const c = d.company, q = d.qualification, ev = d.evidence.filter((e) => e.kind === "fact");
  const sig = ev.filter((e) => WHY_NOW_CATS.includes(e.category)).sort((a, b) => WHY_NOW_CATS.indexOf(a.category) - WHY_NOW_CATS.indexOf(b.category))[0];
  const prod = ev.find((e) => e.category === "product"), last = [...d.evidence.map((e) => e.observed_at), q?.created_at, c.updated_at].filter(Boolean).sort().pop();
  const fit = !q ? "" : `${{ qualified: "They fit your ICP", needs_review: "The fit is unclear", disqualified: "They don't fit your ICP" }[q.decision] || "Scored"}: ${Math.round(q.score)} of 100, you need ${icpLine(q)}.`;
  const rows = [
    ["What they do", c.product ? esc(c.product) : "Not found on their website", srcLink(prod?.source_url || (c.product ? c.website : ""), c.product ? "" : "Research")],
    ["Why now", sig ? esc(sig.claim) : "No timing signal found", sig ? srcLink(sig.source_url) : '<span class="src">Research</span>'],
    ["Next step", `${esc(fit)} ${esc(c.next_action || pathState(c).note)}`, '<span class="src">Fit check</span>']];
  return `<dl class="sum">${rows.map(([k, v, s]) => `<div><dt>${k}</dt><dd>${v} ${s}</dd></div>`).join("")}</dl>${last ? `<p class="small faint">Updated ${relTime(last)}</p>` : ""}`;
}
function factsHtml(d) {
  const c = d.company, p = d.contacts.find((x) => x.is_primary), none = '<span class="faint">Not found</span>', rec = d.crm_record || {};
  const yn = (v, y, n) => v == null ? "" : v ? y : n, said = (c.business_model || "").toLowerCase(), kind = [/^(unclear|unknown)$/i.test(c.business_model || "") ? "" : c.business_model, yn(c.is_saas, "SaaS", "Not SaaS"), yn(c.is_b2b, "B2B", "Not B2B")].filter((k, i) => k && (!i || !said.includes(k.toLowerCase())));
  const F = [["Contact", p ? `<b>${esc(p.name)}</b><br>${esc(p.title || "")}` : none], ["Email", p?.email ? `${esc(p.email)}<br>${emailStatus(p.email_status)}` : none],
    ["Profile", p?.profile_url ? `<a class="link" href="${esc(p.profile_url)}" target="_blank" rel="noopener">${esc(pagePath(p.profile_url))}</a>` : none],
    ["Business", kind.length ? esc([...new Set(kind)].join(", ")) : none], ["Funding", c.funding_stage ? esc(c.funding_stage) : none],
    ["Call", rec.meeting ? `${esc(fmtIST(rec.meeting.start_utc))}<br>${esc(MEETING_LABEL[rec.meeting.status] || rec.meeting.status)}` : "None"],
    ["Emails sent", `${rec.emails_sent ?? 0}`], ...(c.follow_up_due ? [["Check back", esc(fmtDateTime(c.follow_up_due))]] : []), ["Found through", esc(c.source_detail || c.source || "")]];
  return `<dl class="facts">${F.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>`;
}
// One history: emails, replies, your decisions and calls. The agent's own steps fold into one line between them.
function timelineHtml(d, limit = 0) {
  const items = [...d.messages.map((m) => ({ t: m.created_at, k: m.direction === "out" ? "out" : "in", m })), ...d.meetings.map((m) => ({ t: m.created_at || m.start_utc, k: "meet", m })), ...d.events.map((e) => ({ t: e.ts || e.created_at, k: ["approval", "gate"].includes(e.kind) ? "you" : "agent", e }))]
    .filter((x) => x.t).sort((a, b) => new Date(b.t) - new Date(a.t));
  const rows = []; let run = [];
  const flush = () => { if (!run.length) return; const bad = run.filter((x) => x.e.kind === "error").length;
    rows.push(`<li class="k-agent"><i></i><details class="tl-fold"><summary>${plural(run.length, "agent step")}${bad ? `, <span class="t-red">${bad} failed</span>` : ""}<time>${relTime(run[0].t)}</time></summary>${run.map((x) => `<div class="tl-step${x.e.kind === "error" ? " t-red" : ""}"><span>${esc(x.e.summary)}</span><time>${relTime(x.t)}</time></div>`).join("")}</details></li>`); run = []; };
  for (const x of items) {
    if (x.k === "agent") { run.push(x); continue; }
    flush();
    if (x.k === "you") rows.push(`<li class="k-you"><i></i><div class="tl-row"><span>${esc(x.e.summary)}</span><time>${relTime(x.t)}</time></div></li>`);
    else if (x.k === "meet") rows.push(`<li class="k-meet"><i></i><div class="tl-row"><span><b>Call ${esc((MEETING_LABEL[x.m.status] || x.m.status).toLowerCase())}</b> for ${esc(fmtIST(x.m.start_utc))}${x.m.simulated ? " (demo calendar)" : ""}</span><time>${relTime(x.t)}</time></div></li>`);
    else rows.push(`<li class="k-${x.k}"><i></i><details class="tl-mail"><summary><span class="truncate"><b>${x.k === "out" ? "You emailed" : "They replied"}</b> ${esc((x.k === "out" ? x.m.subject : x.m.body || "").replace(/\s+/g, " ").slice(0, 110))}</span>${x.k === "in" && x.m.classification ? classPill(x.m.classification) : ""}<time>${relTime(x.t)}</time></summary><div class="pre small">${esc(x.m.body)}</div>${x.m.delivery === "simulated" ? '<p class="small faint">Simulated send: no email left this machine.</p>' : ""}</details></li>`);
  }
  flush();
  return rows.length ? `<ol class="hist">${(limit ? rows.slice(0, limit) : rows).join("")}</ol>` : '<p class="small muted">Nothing has happened yet.</p>';
}
function bindCompany(root, d, reload) {
  $$("[data-act]", root).forEach((b) => b.onclick = (e) => { e.stopPropagation(); if (b.dataset.act === "move") return moveMenu(b, d.company, reload); companyAction(b, b.dataset.act, d.company, reload); });
}

// ------------------------------------------------------------------ Booking a call: one panel, used from Meetings, the board and a company
async function openBooking({ company = null, start = "", onBooked } = {}) {
  const list = company ? [company] : (await api("GET", "/api/companies?status=sent,replied,meeting_pending,nurture,follow_up_due&sort=name")).filter((x) => !x.opted_out);
  if (!list.length) return toast("Calls can be booked once you have contacted a company.");
  let chosen = null, seq = 0;
  const el = sidePanel({ title: "Book a call", sub: "30 minutes, checked against your calendar and rules", scrim: true,
    body: `<div class="field"><label for="bk-co">With</label><select id="bk-co" class="select" ${list.length === 1 ? "disabled" : ""}>${list.map((x) => `<option value="${x.id}">${esc(x.name)}${x.is_demo ? " (demo)" : ""}</option>`).join("")}</select></div>
      <div class="field"><span class="label">Free times</span><div class="slot-grid" id="bk-slots"><span class="hint">Finding free times</span></div></div>
      <div class="field"><label for="bk-custom">Or another time (IST)</label><input id="bk-custom" type="datetime-local" class="input" step="1800"></div><div id="bk-check" aria-live="polite"></div>`,
    foot: `<button class="btn primary" id="bk-go" type="button" disabled>Pick a time</button>` });
  const sel = $("#bk-co", el), go = $("#bk-go", el), co = () => list.find((x) => x.id === +sel.value);
  const check = async (s, label) => { const n = ++seq; chosen = null; go.disabled = true; go.textContent = "Checking";
    let res; try { res = await api("POST", "/api/meetings/validate", { start: s, company_id: co().id }); } catch (e) { res = { valid: false, violations: [e.message], label: label || "That time" }; }
    if (n !== seq || !el.isConnected) return;
    $("#bk-check", el).innerHTML = res.valid ? "" : `<div class="notice error">${icon("alert", "sm")}<div><b>${esc(res.label)} can't be booked.</b> ${res.violations.map(esc).join(". ")}.</div></div>`;
    chosen = res.valid ? s : null; go.disabled = !res.valid; go.textContent = res.valid ? `Book ${res.label}` : "Pick a time"; };
  const load = async () => { const slots = await api("GET", `/api/meetings/slots?company_id=${co().id}&n=6`); if (!el.isConnected) return;
    $("#bk-slots", el).innerHTML = slots.map((s) => { const [day, time] = s.label.split(", "); return `<button class="slot" type="button" data-slot="${esc(s.start)}"><span class="sd">${esc(day)}</span><span class="sl-t">${esc((time || "").replace(" IST", ""))}</span></button>`; }).join("") || '<span class="hint">No free times in the next two weeks. Change your rules in Settings.</span>';
    $$("[data-slot]", el).forEach((b) => b.onclick = () => { $$("[data-slot]", el).forEach((x) => x.classList.toggle("on", x === b)); $("#bk-custom", el).value = ""; check(b.dataset.slot); });
    const same = start && slots.find((s) => new Date(s.start).getTime() === new Date(start).getTime()); if (same) $(`[data-slot="${CSS.escape(same.start)}"]`, el)?.classList.add("on"); };
  sel.onchange = () => { chosen = null; go.disabled = true; go.textContent = "Pick a time"; $("#bk-check", el).innerHTML = ""; load(); };
  $("#bk-custom", el).onchange = (e) => { $$("[data-slot]", el).forEach((x) => x.classList.remove("on")); if (e.target.value) check(e.target.value); };
  go.onclick = () => withBusy(go, async () => { const c = co(), m = await api("POST", "/api/meetings", { company_id: c.id, start: chosen });
    state.justBooked = m.id; closePanel(false); celebrateBooking({ company: c.name, start: m.start_utc || chosen, meetingId: m.id, simulated: m.simulated }); await refreshMeta(); await onBooked?.(); });
  if (start) { const a = istOf(start); $("#bk-custom", el).value = `${a.day}T${String(Math.floor(a.min / 60)).padStart(2, "0")}:${String(a.min % 60).padStart(2, "0")}`; check(start); }
  await load();
}

// Moving a call always says who will be told, before it happens.
function confirmMove(m, start, reload) {
  const who = firstName(m.contact_name) || m.company, short = (iso) => fmtIST(iso).replace(" IST", ""), from = m.start_utc;
  let asked = false;
  return modal({ ic: "calendar", title: `Move the call with ${m.contact_name ? `${who} at ${m.company}` : m.company}?`, desc: `<b>${esc(short(from))}</b> to <b>${esc(fmtIST(start))}</b>`, confirm: m.simulated ? "Move the call" : `Move and notify ${who}`, cancel: "Keep the time",
    body: `<div class="notice ${m.simulated ? "" : "info"}">${icon(m.simulated ? "info" : "send", "sm")}<div>${m.simulated ? "Demo calendar: nobody will be told." : `Google will email ${esc(who)} the new time as soon as you confirm.`}</div></div>
      ${m.status === "confirmed" ? '<button class="link small" type="button" id="ask-first">Draft a message instead, and leave the call where it is</button>' : ""}`,
    onOpen: (ov) => { $("#ask-first", ov)?.addEventListener("click", async (e) => { if (asked) return; asked = true; const b = e.currentTarget;
      try { const res = await api("POST", `/api/meetings/${m.id}/ask-move`, { start }); $("[data-x]", ov).click(); toast("Message drafted. The call has not moved."); location.hash = `#/approvals?draft=${res.draft_id}`; }
      catch (err) { asked = false; $(".modal-error", ov).textContent = err.data?.violations?.length ? err.data.violations.join(". ") : err.message; b.focus(); } }); },
    onConfirm: async () => { try { await api("POST", `/api/meetings/${m.id}/reschedule`, { start }); } catch (e) { throw new Error(e.data?.violations?.length ? e.data.violations.join(". ") : e.message); }
      state.justBooked = m.id; toast(`Call with ${m.company} moved to ${fmtIST(start)}`, "ok", { label: "Move again", undo: async () => pickNewTime({ ...m, start_utc: new Date(start).toISOString() }, reload) }); await reload(); } });
}
async function pickNewTime(m, reload) {
  const slots = await api("GET", `/api/meetings/slots?company_id=${m.company_id}&n=6`); let pick = null;
  return modal({ ic: "calendar", title: `New time for ${m.company}`, desc: `Now: ${esc(fmtIST(m.start_utc))}`, confirm: "Continue",
    body: `<div class="slot-grid">${slots.map((s) => { const [day, time] = s.label.split(", "); return `<button class="key slot" type="button" data-s="${esc(s.start)}"><span class="sd">${esc(day)}</span><span class="sl-t">${esc((time || "").replace(" IST", ""))}</span></button>`; }).join("")}</div><div class="field"><label for="rs">Or another time (IST)</label><input id="rs" type="datetime-local" class="input" step="1800"></div>`,
    onOpen: (ov) => { $$("[data-s]", ov).forEach((x) => x.onclick = () => { $$("[data-s]", ov).forEach((y) => y.classList.toggle("on", y === x)); pick = x.dataset.s; $("#rs", ov).value = ""; }); $("#rs", ov).oninput = (e) => { pick = e.target.value ? `${e.target.value}:00+05:30` : null; $$("[data-s]", ov).forEach((y) => y.classList.remove("on")); }; },
    onConfirm: async () => { if (!pick) throw new Error("Choose a new time first"); const v = await api("POST", "/api/meetings/validate", { start: pick, company_id: m.company_id, meeting_id: m.id }); if (!v.valid) throw new Error(`${v.label} can't be used. ${v.violations.join(". ")}`); setTimeout(() => confirmMove(m, pick, reload), 0); } });
}

function weekDrag(root, meetings, busy, rules, reload) {
  const iso = (day, min) => `${day}T${String(Math.floor(min / 60)).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}:00+05:30`, hm = (min) => `${String(Math.floor(min / 60)).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`;
  const problem = (m, day, min) => { const s = new Date(iso(day, min)).getTime(), e = s + 1800000, gap = rules.buffer_minutes * 60000;
    if (s < Date.now() + rules.min_lead_hours * 3600000) return `Needs ${rules.min_lead_hours} h notice`;
    for (const x of [...busy.map((b) => [b.start, b.end, b.title || "a busy time"]), ...meetings.filter((o) => o.id !== m.id).map((o) => [o.start_utc, o.end_utc, o.company])]) { const a = new Date(x[0]).getTime(), b = new Date(x[1]).getTime();
      if (a < e && b > s) return `Clashes with ${x[2]}`; if (a < e + gap && b > s - gap) return `Needs ${rules.buffer_minutes} min around ${x[2]}`; }
    return ""; };
  makeDraggable(root, { item: ".wk-meet[data-m]",
    start: (el) => { const m = meetings.find((x) => x.id === +el.dataset.m); if (!m || m.status !== "confirmed") return null; closeWeekPop(false); root.classList.add("dragging"); const mark = document.createElement("div"); mark.className = "wk-drop"; return { m, mark }; },
    over: (d, x, y) => { const cell = document.elementsFromPoint(x, y).find((n) => n.classList.contains("wk-cell")), col = cell?.closest(".wk-col"); if (!col || !root.contains(col)) { d.mark.remove(); d.at = null; return; }
      const min = +cell.dataset.min, n = (min - 600) / 30; if (d.at && d.at.day === col.dataset.day && d.at.min === min) return;
      d.at = { day: col.dataset.day, min, bad: problem(d.m, col.dataset.day, min) }; if (new Date(iso(d.at.day, min)).getTime() === new Date(d.m.start_utc).getTime()) d.at.same = true;
      d.mark.style.top = `${n / 16 * 100}%`; d.mark.classList.toggle("bad", !!d.at.bad); col.appendChild(d.mark); const g = dragNow?.ghost; // the card in your hand says the time and whether it works
      if (g) { g.classList.toggle("bad", !!d.at.bad); g.innerHTML = `<b>${esc(d.at.same ? "Where it is now" : d.at.bad || "Free")}</b><span>${hm(min)}</span>`; } },
    drop: (d) => { if (!d.at || d.at.same) return null; if (d.at.bad) { toast(d.at.bad, "error"); return null; } const start = iso(d.at.day, d.at.min); setTimeout(() => confirmMove(d.m, start, reload), 200); return null; }, // the call only moves once you confirm
    end: (d) => { d.mark.remove(); root.classList.remove("dragging"); } });
}
