/* Pipeline board: every company as a card you can drag, one side panel, and the moves a person may make.
   Which moves exist, and why the others don't, always comes from the server (app/agents/moves.py). */
"use strict";

const COL_SHORT = { researching: "Researching", decision: "Needs a decision", drafting: "Drafting", approval: "Approval", contacted: "Contacted", replied: "Replied", booked: "Meeting booked", closed: "Closed" };
const MOVE_ORDER = [["researching", "Researching"], ["drafting", "Drafting"], ["approval", "Approval"], ["contacted", "Contacted"], ["replied", "Replied"], ["booked", "Meeting booked"],
  ["disqualified", "Not a fit"], ["nurture", "Nurture"], ["closed_lost", "Closed lost"], ["cancelled", "Cancelled"]];
const inStage = (iso) => { const h = (Date.now() - new Date(iso)) / 3600000; return h < 1 ? "just now" : h < 24 ? `${Math.floor(h)}h in stage` : `${Math.floor(h / 24)}d in stage`; };

// The move menu shows only what you can do now, in words that say what will happen. A row that does nothing never
// looks like a button: the other stages, and why they are closed, sit in plain text behind one line.
const MOVE_SAY = {
  "researching:research": ["Research again", "Reads their website again", "refresh"], "drafting:rewrite": ["Change the email", "Choose how to rewrite it", "edit"],
  "drafting:add_contact": ["Add a contact", "The agent then writes the email", "user"], "drafting:qualify": ["Mark as a fit", "The agent finds a contact and writes the email", "check"],
  "drafting:open_draft": ["Open the waiting follow-up", "Read it, change it or send it", "mailcheck"], "drafting:follow_up": ["Write a follow-up", "It waits for your approval", "edit"],
  "drafting:find_contact": ["Find a contact", "The agent then writes the email", "search"], "drafting:redraft": ["Write a new email", "It waits for your approval", "edit"],
  "contacted:open_draft": ["Read and send the email", "You approve before it goes", "send"], "booked:book": ["Book a call", "Pick a free time together", "calendar"],
  "disqualified:disqualify": ["Not a fit", "Takes it off your list. You can undo this", "x"], "nurture:nurture": ["Check back later", "You are reminded on the day you pick", "clock"],
  "closed_lost:close": ["Close as lost", "Nothing is sent to them", "x"], "closed_lost:close_booked": ["Close as lost", "This also cancels the booked call", "x"], "cancelled:cancel": ["Stop the agent", "Finished work is kept", "stop"] };
const MOVE_OUT = ["disqualified", "nurture", "closed_lost", "cancelled"], MOVE_STEPS = ["researching", "drafting", "approval", "contacted", "replied", "booked"];
async function moveMenu(anchor, c, reload) {
  const open = $(".mv"); if (open) { open.close(); if (open.anchor === anchor) return; }
  if (!c.moves) c = (await api("GET", `/api/companies/${c.id}`)).company;
  $$(".menu").forEach((x) => x.remove());
  const names = Object.fromEntries(MOVE_ORDER), all = MOVE_ORDER.map(([k]) => k).filter((k) => c.moves[k]), can = all.filter((k) => c.moves[k].mode !== "refuse");
  const no = all.filter((k) => c.moves[k].mode === "refuse" && k !== c.column && c.moves[k].title !== "It is already here"), same = new Set(no.map((k) => c.moves[k].title));
  const btn = (k) => { const [t, s, ic] = MOVE_SAY[`${k}:${c.moves[k].action}`] || [names[k], c.moves[k].title, "arrow"];
    return `<button type="button" class="mv-b${k === "contacted" ? " main" : ""}${MOVE_OUT.includes(k) ? " out" : ""}" data-to="${k}">${pic(ic)}<span class="mv-t"><b>${esc(t)}</b><small>${esc(s)}</small></span>${t === names[k] ? "" : `<em>${esc(names[k])}</em>`}</button>`; };
  const go = can.filter((k) => !MOVE_OUT.includes(k)).sort((x, y) => (y === "contacted") - (x === "contacted")), out = can.filter((k) => MOVE_OUT.includes(k));
  const at = c.column === "decision" ? 0 : MOVE_STEPS.indexOf(c.column), el = document.createElement("div");
  el.className = "menu mv"; el.setAttribute("role", "dialog"); el.setAttribute("aria-label", `Move ${c.name}`);
  el.innerHTML = `<header>${face(c, "avatar")}<div><h3>${esc(c.name)}</h3><p>Now in <b>${esc(COL_SHORT[c.column] || c.status_label)}</b></p></div><button type="button" class="mv-x" aria-label="Close">${icon("x", "sm")}</button></header>
    ${at < 0 ? "" : `<div class="mv-tr${c.column === "decision" ? " wait" : ""}" role="img" aria-label="Step ${at + 1} of ${MOVE_STEPS.length}">${MOVE_STEPS.map((k, n) => `<i class="${n < at ? "did" : n === at ? "here" : ""}"></i>`).join("")}</div>`}
    ${go.length ? `<h4>What you can do now</h4><div class="mv-l">${go.map(btn).join("")}</div>` : ""}${out.length ? `<h4>Take it off the board</h4><div class="mv-l">${out.map(btn).join("")}</div>` : ""}
    ${!can.length ? `<p class="mv-none">${esc([...same][0] || "There is nothing to move right now.")}</p>` : no.length ? `<details><summary>Why not another stage?${icon("chevron", "sm")}</summary><dl>${same.size === 1 ? `<div><dd>${esc([...same][0])}</dd></div>` : no.map((k) => `<div><dt>${esc(names[k])}</dt><dd>${esc(c.moves[k].title)}</dd></div>`).join("")}</dl></details>` : ""}`;
  const scrim = document.createElement("div"); scrim.className = "mv-scrim"; document.body.append(scrim, el); el.anchor = anchor;
  const place = () => { if (smallScreen()) { el.style.cssText = ""; return; } // a sheet from the bottom on a phone
    el.style.maxHeight = `${innerHeight - 16}px`; el.style.bottom = "auto";
    const r = anchor.getBoundingClientRect(), h = el.offsetHeight, w = el.offsetWidth, up = r.top - 16 >= h && innerHeight - r.bottom - 16 < h, fits = up || innerHeight - r.bottom - 16 >= h;
    let x = r.left + w <= innerWidth - 8 ? r.left : r.right - w, y = up ? r.top - h - 8 : r.bottom + 8;
    if (!fits) { x = r.right + 8 + w <= innerWidth - 8 ? r.right + 8 : r.left - w - 8; y = r.top - h / 2; } // no room above or below: beside the button
    el.style.left = `${Math.max(8, Math.min(x, innerWidth - w - 8))}px`; el.style.top = `${Math.max(8, Math.min(y, innerHeight - h - 8))}px`; el.classList.toggle("up", up); };
  const close = (back) => { el.remove(); scrim.remove(); document.removeEventListener("pointerdown", off, true); removeEventListener("hashchange", close); removeEventListener("resize", place); if (back === true && anchor.isConnected) anchor.focus({ preventScroll: true }); };
  const off = (e) => { if (!el.contains(e.target) && !anchor.contains(e.target)) close(); };
  el.close = close; place(); Promise.all((anchor.closest(".side-panel")?.getAnimations() || []).map((x) => x.finished)).then(() => el.isConnected && place(), () => {}); document.addEventListener("pointerdown", off, true); addEventListener("hashchange", close); addEventListener("resize", place);
  $(".mv-x", el).onclick = () => close(true); $("details", el)?.addEventListener("toggle", place);
  $$("[data-to]", el).forEach((x) => x.onclick = () => { close(true); moveCompany(c, x.dataset.to, reload); });
  el.addEventListener("keydown", (e) => { const list = $$("button:not(.mv-x), summary", el), n = list.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(true); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); list[(n + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length]?.focus(); } });
  ($(".mv-b", el) || $(".mv-x", el)).focus({ preventScroll: true });
}

// Carry out one move. Nothing here approves or sends an email: those moves open the email instead.
async function moveCompany(c, to, reload) {
  const m = c.moves?.[to]; if (!m) return;
  if (m.mode === "refuse") return toast(m.title, "error");
  const label = Object.fromEntries(MOVE_ORDER)[to];
  const post = (body = {}) => api("POST", `/api/companies/${c.id}/move`, { to, ...body });
  const done = async (msg, action) => { state.movedId = c.id; finderCache = null; toast(msg, "ok", action); await refreshMeta(); await reload(); };
  if (m.action === "open_draft") { location.hash = `#/approvals?draft=${c.draft_id}`; return; }
  if (m.action === "rewrite") { location.hash = `#/approvals?draft=${c.draft_id}&rewrite=1`; return; }
  if (m.action === "add_contact") return addContactModal(c, reload);
  if (m.action === "book") return openBooking({ company: c, onBooked: reload });
  if (m.action === "disqualify") {
    try { await post(); } catch (e) { return toast(e.message, "error"); }
    return done(`${c.name} marked as not a fit`, { label: "Undo", undo: async () => { await api("POST", `/api/companies/${c.id}/undo-not-a-fit`); state.movedId = c.id; toast(`${c.name} is back where it was`); await refreshMeta(); await reload(); } });
  }
  if (m.action === "nurture") {
    const iso = (n) => istOf(new Date(Date.now() + n * 86400000).toISOString()).day;
    return modal({ title: "Check back when?", ic: "clock", desc: esc(m.detail), confirm: "Park until then",
      body: `<div class="dlg-pick">${[[14, "In 2 weeks"], [30, "In a month"], [90, "In 3 months"]].map(([n, l]) => `<button class="key${n === 14 ? " on" : ""}" type="button" data-d="${iso(n)}">${l}</button>`).join("")}</div>
        <div class="field"><label for="cb">Or on this day</label><input id="cb" class="input" type="date" min="${iso(1)}" value="${iso(14)}"></div><div class="field"><label for="cn2">Note (optional)</label><input id="cn2" class="input" placeholder="e.g. Budget opens in April"></div>`,
      onOpen: (ov) => $$("[data-d]", ov).forEach((b) => b.onclick = () => { $("#cb", ov).value = b.dataset.d; $$("[data-d]", ov).forEach((x) => x.classList.toggle("on", x === b)); }),
      onConfirm: async (ov) => { await post({ check_back: $("#cb", ov).value, note: $("#cn2", ov).value }); await done(`${c.name} parked. You'll be reminded on ${new Date(`${$("#cb", ov).value}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}`); } });
  }
  if (m.action === "close" || m.action === "close_booked") {
    const booked = m.action === "close_booked";
    return modal({ title: m.title, confirm: booked ? "Cancel the call and close" : "Close as lost", danger: true, desc: booked ? "A call is booked with them. Closing the company cancels that call." : "Any drafted answer is withdrawn. Nothing is sent to them.",
      body: `<div class="field"><label for="cl">Why? (optional)</label><input id="cl" class="input" placeholder="e.g. Chose another vendor"></div>`,
      onConfirm: async (ov) => { await post({ note: $("#cl", ov).value, cancel_meeting: booked }); await done(`${c.name} closed as lost`); } });
  }
  return modal({ title: m.title, ic: "move", desc: esc(m.detail), confirm: m.button || `Move to ${label}`, onConfirm: async () => {
    const res = await post();
    if (res.draft_id) { toast("Follow-up drafted. Review it before sending."); location.hash = `#/approvals?draft=${res.draft_id}`; return; }
    await done(m.action === "cancel" ? `Agent stopped on ${c.name}` : `${c.name} moved. The agent has started.`); } });
}

const smallScreen = () => matchMedia("(max-width: 700px)").matches;

// ------------------------------------------------------------------ Board
const boardOpen = { researching: false, closed: false, more: {} }; // which folded columns are open, for this visit
function drawBoard(host, all, reload) {
  const by = {}; for (const c of all) (by[c.column] = by[c.column] || []).push(c);
  for (const k in by) { by[k].sort((a, b) => new Date(a.since) - new Date(b.since));
    const at = by[k].findIndex((c) => c.id === state.movedId); if (at >= (boardOpen.more[k] || 20)) boardOpen.more[k] = at + 1; } // a card that just moved is always in view
  const old = $(".board", host), sx = old?.scrollLeft || 0, sy = Object.fromEntries($$(".b-col", host).map((x) => [x.dataset.col, $(".b-cards", x)?.scrollTop || 0]));
  const was = state.movedId && $(`.b-card[data-id="${state.movedId}"]`, host)?.getBoundingClientRect();
  const card = (c) => `<article class="b-card" data-id="${c.id}" tabindex="0" style="--c:${faceColor(c.name)}" aria-label="${esc(c.name)}, ${esc(c.status_label)}"><div class="bc-top">${face(c, "avatar bc-face")}<div class="bc-id"><b>${esc(c.name)}</b><small>${c.contact ? esc(c.contact.name) : "No contact yet"}</small></div><button class="btn sm ghost icon" type="button" data-nodrag data-move="${c.id}" aria-label="Move ${esc(c.name)} to another stage" title="Move this company">${icon("dots")}</button></div>
      <div class="bc-row">${statusPill(c.status, c.status_label)}${c.icp_score != null ? `<span class="bc-fit" title="Fit score">Fit <b>${Math.round(c.icp_score)}</b></span>` : isWorking(c) ? pending("The agent is scoring this company") : ""}</div>${c.icp_score != null ? `<i class="bc-tube" aria-hidden="true"><i style="width:${Math.max(0, Math.min(100, Math.round(c.icp_score)))}%"></i></i>` : ""}
      ${c.why_now ? `<p class="bc-why" title="${esc(`From ${pagePath(c.why_now.source_url) || "their site"}`)}">${esc(c.why_now.claim)}</p>` : c.status === "failed" && c.last_error ? `<p class="bc-why">${esc(c.last_error)}</p>` : ""}
      <div class="bc-foot"><span class="bc-age">${icon("clock", "sm")}${inStage(c.since)}</span>${demoTag(c)}</div></article>`;
  const col = (k) => { const xs = by[k] || [], folded = (k === "researching" || k === "closed" || !xs.length) && !boardOpen[k], n = boardOpen.more[k] || 20;
    if (folded) return `<section class="b-col folded" data-col="${k}"><button type="button" data-unfold="${k}" ${xs.length ? "" : "disabled"} aria-label="${COL_SHORT[k]}, ${plural(xs.length, "company")}${xs.length ? ". Open" : ""}"><b>${xs.length}</b><span>${COL_SHORT[k]}</span></button>${k === "closed" ? `<div class="b-targets">${["disqualified", "nurture", "closed_lost", "cancelled"].map((t) => `<div class="b-target" data-to="${t}"><b>${Object.fromEntries(MOVE_ORDER)[t]}</b><small></small></div>`).join("")}</div>` : '<p class="b-why"></p>'}</section>`;
    return `<section class="b-col" data-col="${k}"><header><h2>${COL_SHORT[k]}</h2><b>${xs.length}</b>${boardOpen[k] ? `<button class="btn sm ghost icon" type="button" data-fold="${k}" aria-label="Fold ${COL_SHORT[k]}">${icon("x", "sm")}</button>` : ""}</header><p class="b-why"></p>
      <div class="b-cards">${xs.slice(0, n).map(card).join("")}${xs.length > n ? `<button class="btn sm b-more" type="button" data-more="${k}">Show ${Math.min(20, xs.length - n)} more</button>` : ""}</div>
      ${k === "closed" ? `<div class="b-targets">${["disqualified", "nurture", "closed_lost", "cancelled"].map((t) => `<div class="b-target" data-to="${t}"><b>${Object.fromEntries(MOVE_ORDER)[t]}</b><small></small></div>`).join("")}</div>` : ""}</section>`; };
  host.innerHTML = `<p class="small muted b-note">Longest waiting first. Drag a card, or use its menu. Moving a card never sends an email.</p><div class="board">${Object.keys(COL_SHORT).map(col).join("")}</div>`;
  const root = $(".board", host); root.scrollLeft = sx;
  $$(".b-col", root).forEach((x) => { const b = $(".b-cards", x); if (b) b.scrollTop = sy[x.dataset.col] || 0; });
  const get = (id) => all.find((c) => c.id === +id), redraw = () => drawBoard(host, all, reload);
  // after a move, the card travels from where it was to where it is now, then stays marked for a moment
  if (state.movedId) { const el = $(`.b-card[data-id="${state.movedId}"]`, root); state.movedId = null;
    if (el) { el.scrollIntoView({ block: "nearest", inline: "nearest" }); const to = el.getBoundingClientRect(); el.classList.add("just-moved");
      if (was && animateOK()) el.animate([{ transform: `translate(${was.left - to.left}px, ${was.top - to.top}px)` }, { transform: "none" }], { duration: 220, easing: "cubic-bezier(.23,1,.32,1)" }); } }
  $$("[data-unfold]", root).forEach((b) => b.onclick = () => { boardOpen[b.dataset.unfold] = true; redraw(); });
  $$("[data-fold]", root).forEach((b) => b.onclick = () => { boardOpen[b.dataset.fold] = false; redraw(); });
  $$("[data-more]", root).forEach((b) => b.onclick = () => { boardOpen.more[b.dataset.more] = (boardOpen.more[b.dataset.more] || 20) + 20; redraw(); });
  $$("[data-move]", root).forEach((b) => b.onclick = (e) => { e.stopPropagation(); moveMenu(b, get(b.dataset.move), reload); });
  $$(".b-card", root).forEach((el) => { el.onclick = (e) => { if (!e.target.closest("[data-move]")) openCompany(+el.dataset.id, reload); }; el.onkeydown = (e) => { if (e.key === "Enter" && e.target === el) openCompany(+el.dataset.id, reload); }; });
  const spot = (x, y) => { const at = document.elementFromPoint(x, y); return at?.closest(".b-target") || at?.closest(".b-col"); };
  const keyOf = (s) => !s || !root.contains(s) ? null : s.dataset.to || (s.dataset.col === "closed" ? null : s.dataset.col);
  makeDraggable(root, { item: ".b-card", scroll: () => [root, ...$$(".b-cards", root)],
    start: (el) => { const c = get(el.dataset.id); if (!c?.moves) return null; root.classList.add("dragging");
      $$(".b-col:not([data-col=closed]), .b-target", root).forEach((s) => { const k = keyOf(s), here = k === c.column, m = c.moves[k];
        s.classList.toggle("ok", !here && !!m && m.mode !== "refuse"); s.classList.toggle("no", !here && (!m || m.mode === "refuse"));
        const w = $(".b-why, small", s); if (w) w.textContent = here ? "" : !m ? "Comes here by itself when the agent needs you" : m.mode === "refuse" ? m.title : m.mode === "now" ? "Moves now. You can undo it" : m.mode === "open" && m.action === "open_draft" ? "Opens the email. Nothing is sent" : m.title; });
      return { c }; },
    over: (d, x, y) => { const s = spot(x, y); if (s === d.s) return; d.s?.classList.remove("over"); d.s = s; s?.classList.add("over"); },
    drop: (d, x, y) => { const s = spot(x, y), k = keyOf(s), m = d.c.moves[k];
      if (!k || k === d.c.column) return null;
      if (!m || m.mode === "refuse") { toast(m?.title || "Comes here by itself when the agent needs you", "error"); return null; }
      setTimeout(() => moveCompany(d.c, k, reload), m.mode === "now" ? 0 : 200);
      return m.mode === "now" ? s.getBoundingClientRect() : null; }, // the card really moves only after the step it opens is done
    end: () => { root.classList.remove("dragging"); $$(".ok, .no, .over", root).forEach((s) => s.classList.remove("ok", "no", "over")); $$(".b-why, .b-target small", root).forEach((w) => { w.textContent = ""; }); } });
}

// ------------------------------------------------------------------ Side panel: one company, without leaving the list
async function openCompany(id, reload) {
  if (smallScreen()) { location.hash = `#/company/${id}`; return; }
  const draw = async () => {
    const d = await api("GET", `/api/companies/${id}`), c = d.company, again = async () => { await reload?.(); if (openPanel?.key === id) await draw(); };
    const el = sidePanel({ title: `${esc(c.name)} ${demoTag(c)}`, sub: `<a class="link" href="${esc(c.website)}" target="_blank" rel="noopener">${esc(c.domain)}</a>`,
      body: `<div class="sp-stat">${statusPill(c.status, c.status_label)}${c.icp_score != null ? `<span>Fit <b>${Math.round(c.icp_score)}</b> of 100</span>` : ""}<span class="muted">${inStage(c.since)}</span></div>${stageLine(c)}
        ${companyAlerts(c)}<section class="sp-sec">${summaryHtml(d)}</section><section class="sp-sec"><h3>Facts</h3>${factsHtml(d)}</section>
        <section class="sp-sec"><h3>Latest</h3>${timelineHtml(d, 4)}</section>`,
      foot: `${mainActionHtml(d)}<button class="btn" type="button" data-act="move">${icon("columns")}Move</button><a class="btn" href="#/company/${id}">Open full page</a>` });
    openPanel.key = id; bindCompany(el, d, again);
  };
  await draw();
}
