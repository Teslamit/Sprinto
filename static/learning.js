/* Learning: what the agent picked up from your edits, as rules you can switch on and off, see at work on a real
   email, and teach yourself. Nothing here sends or changes an email that is already written. */
"use strict";

const LR_NAMES = { first: "their first name", sender: "your name", company: "their company" };
const lrFill = (v) => esc(v).replace(/\{(first|sender|company)\}/g, (m, k) => `<em class="lr-ph">${LR_NAMES[k]}</em>`);
// A rule as a sentence: what the agent does from now on
const LR_RULE = {
  avoid_phrase: (v) => ["Never says", `<s>${esc(v)}</s>`], avoid_sentence: (v) => ["Leaves this out", `<s>${esc(v)}</s>`],
  greeting: (v) => ["Opens with", lrFill(v)], sign_off: (v) => ["Signs off with", lrFill(v).replace(/\n/g, "<br>")], cta: (v) => ["Ends by asking", lrFill(v)],
  max_words: (v) => ["Keeps emails under", `${esc(v)} words`], subject_case: () => ["Writes subjects in", "lowercase"], note: (v) => ["Remembers", esc(v)] };
const lrRule = (p) => (LR_RULE[p.kind] || LR_RULE.note)(p.value);
const LR_ICON = { avoid_phrase: "x", avoid_sentence: "x", greeting: "user", sign_off: "edit", cta: "send", max_words: "file", subject_case: "text", note: "memory" };
// What one of your edits told the agent
const lrSaw = (o) => ({ avoid_phrase: `You removed <s>${esc(o.value)}</s>`, avoid_sentence: "You removed a sentence", greeting: "You changed the greeting", sign_off: "You changed the sign-off",
  cta: "You changed the closing question", max_words: `You shortened it to ${esc(o.value)} words`, subject_case: "You changed the subject style" }[o.kind] || "You changed the style");

// ------------------------------------------------------------------ See a rule at work, on a real waiting email
async function learnPreview(box, prefs) {
  if (!box) return null;
  const usable = prefs.filter((p) => p.status !== "removed");
  const none = (t, s) => { box.innerHTML = `<div class="lr-none">${pic("mail")}<div><b>${t}</b><p>${s}</p></div></div>`; return null; };
  if (!usable.length) return none("No rules to try yet", "Teach a rule, then see here what it changes in a real email.");
  let drafts = [];
  try { drafts = (await api("GET", "/api/drafts?status=draft")).filter((x) => x.kind === "initial"); } catch { /* shown below */ }
  if (!drafts.length) return none("No first email is waiting", "This uses a real email, so it fills in when the agent writes the next one.");
  drafts = drafts.slice(0, 40);
  const on = new Set(usable.filter((p) => p.status === "active").map((p) => p.id));
  box.innerHTML = `<div class="lr-pick"><label for="lp-d">Email to</label><select id="lp-d" class="select">${drafts.map((x) => `<option value="${x.id}">${esc(x.company.name)}</option>`).join("")}</select>
      <button class="btn k3 icon" type="button" data-step="-1" aria-label="Previous email">${icon("back")}</button><button class="btn k3 icon" type="button" data-step="1" aria-label="Next email">${icon("arrow")}</button></div>
    <div class="lr-keys" role="group" aria-label="Rules to try">${usable.map((p) => { const [a, b] = lrRule(p); return `<button class="lr-key" type="button" data-lp="${p.id}" aria-pressed="${on.has(p.id)}"><i>${icon("check", "sm")}</i><span>${a} ${b}</span></button>`; }).join("")}</div>
    <div id="lp-out" aria-live="polite"></div>`;
  let seq = 0; const sel = $("#lp-d", box), out = $("#lp-out", box), keys = $$("[data-lp]", box);
  const run = async () => {
    const mine = ++seq; keys.forEach((b) => b.setAttribute("aria-pressed", on.has(+b.dataset.lp)));
    try {
      const r = await api("POST", "/api/learning/preview", { draft_id: +sel.value, pref_ids: [...on] });
      if (mine !== seq) return;
      const subj = r.subject_after !== r.subject_before, changed = subj || r.after.trim() !== r.before.trim(), top = Math.max(r.words_before, r.words_after, 1);
      const tube = (l, n, c) => `<div class="lr-tb"><span>${l}</span><i class="${c}"><i style="width:${Math.max(6, Math.round(n / top * 100))}%"></i></i><b>${n} words</b></div>`;
      out.innerHTML = `${changed ? `<div class="lr-tubes">${tube("Before", r.words_before, "was")}${tube("After", r.words_after, "now")}</div>` : `<p class="lr-same">${icon("check", "sm")}<span>${on.size ? "This email already follows these rules, so nothing changes." : "No rule is switched on here, so the email stays as written."}</span></p>`}
        <div class="lr-paper"><div class="lr-sub"><small>Subject</small><b>${subj ? wordDiff(r.subject_before, r.subject_after) : esc(r.subject_before)}</b></div><div class="lr-body">${changed ? wordDiff(r.before, r.after) : esc(r.before)}</div></div>
        ${changed ? '<p class="lr-legend"><del>Taken out</del><ins>Put in</ins></p>' : ""}`;
    } catch (e) { if (mine === seq) out.innerHTML = `<p class="error-text">${esc(e.message)}</p>`; }
  };
  const step = (n) => { sel.selectedIndex = (sel.selectedIndex + n + drafts.length) % drafts.length; run(); };
  sel.onchange = run;
  $$("[data-step]", box).forEach((b) => { b.hidden = drafts.length < 2; b.onclick = () => step(+b.dataset.step); });
  keys.forEach((b) => b.onclick = () => { const id = +b.dataset.lp; on.has(id) ? on.delete(id) : on.add(id); run(); });
  await run();
  // show one rule on its own, on an email it really changes when there is one
  return async (p) => {
    on.clear(); on.add(p.id);
    if (p.kind === "avoid_phrase") { const i = drafts.findIndex((x) => `${x.subject} ${x.original_body || x.body || ""}`.toLowerCase().includes(String(p.value).toLowerCase())); if (i >= 0) sel.selectedIndex = i; }
    await run();
  };
}

// ------------------------------------------------------------------ Teach or change a rule
const LR_KINDS = [["avoid_phrase", "Words to avoid", "x"], ["max_words", "Email length", "file"], ["greeting", "Greeting", "user"], ["cta", "Closing question", "send"], ["sign_off", "Sign-off", "edit"], ["subject_case", "Lowercase subjects", "text"]];
const LR_FORM = {
  avoid_phrase: { l: "Which words should it never use?", ph: "e.g. on autopilot" },
  max_words: { l: "Most words in one email", num: true, picks: ["60", "80", "100", "120"], ph: "Your own number" },
  greeting: { l: "How should it say hello?", ph: "Hi {first},", picks: ["Hi {first},", "Hey {first},", "Hello {first},"], hint: true },
  cta: { l: "What should it ask at the end?", ph: "Open to a quick call next week?", picks: ["Open to a quick call next week?", "Worth a 30-minute look?"] },
  sign_off: { l: "How should it sign off?", area: true, picks: ["Best,\n{sender}", "Thanks,\n{sender}", "Cheers,\n{sender}"], hint: true },
  avoid_sentence: { l: "Sentence to leave out", area: true }, note: { l: "What should it remember?", area: true } };
function ruleForm(p, saved) {
  let kind = p?.kind || "avoid_phrase";
  const draw = (ov) => {
    const f = LR_FORM[kind], box = $(".lr-f", ov);
    box.innerHTML = !f ? '<p class="lr-fixed">Every subject line will be written in lowercase. There is nothing else to fill in.</p>' : `<div class="field"><label for="lr-v">${f.l}</label>
      ${f.picks ? `<div class="lr-picks">${f.picks.map((x, i) => `<button class="btn k3" type="button" data-pick="${i}">${lrFill(x.replace(/\n/g, " "))}</button>`).join("")}</div>` : ""}
      ${f.area ? '<textarea id="lr-v" class="textarea" rows="3"></textarea>' : `<input id="lr-v" class="input" ${f.num ? 'type="number" min="20" max="400" inputmode="numeric"' : ""} placeholder="${esc(f.ph || "")}">`}
      ${f.hint ? '<span class="hint">{first} becomes their first name and {sender} becomes yours.</span>' : ""}</div>`;
    const v = $("#lr-v", ov); if (v && p) v.value = p.value;
    const mark = () => $$("[data-pick]", ov).forEach((b) => b.classList.toggle("primary", f.picks[+b.dataset.pick] === v.value));
    if (v) { v.oninput = mark; mark(); }
    $$("[data-pick]", ov).forEach((b) => b.onclick = () => { v.value = f.picks[+b.dataset.pick]; mark(); });
  };
  return modal({ title: p ? "Change this rule" : "Teach a rule", ic: "memory", desc: p ? "Your wording replaces what the agent worked out." : "The next emails the agent writes will follow it. Emails already waiting stay as they are.", wide: !p, confirm: p ? "Save rule" : "Teach it",
    body: `${p ? "" : `<div class="lr-kinds" role="radiogroup" aria-label="Kind of rule">${LR_KINDS.map(([k, l, ic]) => `<button type="button" role="radio" class="lr-kind" data-k="${k}" aria-checked="${k === kind}">${pic(ic)}<b>${l}</b></button>`).join("")}</div>`}<div class="lr-f"></div>`,
    onOpen: (ov) => { draw(ov); $$("[data-k]", ov).forEach((b) => b.onclick = () => { kind = b.dataset.k; $$("[data-k]", ov).forEach((x) => x.setAttribute("aria-checked", x === b)); draw(ov); $("#lr-v", ov)?.focus(); }); },
    onConfirm: async (ov) => {
      const value = kind === "subject_case" ? "lowercase" : $("#lr-v", ov).value.trim();
      if (!value) throw new Error("Fill this in first");
      if (p) await api("PUT", `/api/preferences/${p.id}`, { value }); else await api("POST", "/api/preferences", { kind, value });
      saved(p ? "Rule changed" : "Rule taught. The next email uses it");
    } });
}

// ------------------------------------------------------------------ Page
async function pageLearning(main, r = { query: {} }) {
  if (LR_TABS.some(([k]) => k && k === r.query.tab)) return learningTab(main, r.query.tab);
  const d = await api("GET", "/api/learning"), st = d.stats, need = d.min_support, 
    // rules waiting for an answer come first; the rest never change places, so switching one off does not move it away from the pointer
    prefs = [...d.preferences].sort((x, y) => (y.status === "suggested") - (x.status === "suggested") || x.id - y.id);
  const active = prefs.filter((p) => p.status === "active").length, asks = prefs.filter((p) => p.status === "suggested").length;
  const companyOf = Object.fromEntries(d.history.map((h) => [h.id, h.company]));
  const stop = (tone, art, n, label, to) => `<li style="--t:${tone}"><button type="button" class="lr-st" data-to="${to}">${art}<b>${n}</b><span>${label}</span></button></li>`;
  const from = (p) => { const names = [...new Set((p.evidence?.draft_ids || []).map((id) => companyOf[id]).filter(Boolean))];
    return p.source === "manual" ? `<span class="lr-from"><i class="lr-you">${icon("user", "sm")}</i>You taught this</span>`
      : names.length ? `<span class="lr-from">${names.slice(0, 3).map((n) => face({ name: n }, "avatar")).join("")}Learned from your edit to ${esc(names.slice(0, 2).join(" and "))}${names.length > 2 ? ` and ${names.length - 2} more` : ""}</span>` : '<span class="lr-from">Learned from your edits</span>'; };
  const card = (p) => { const [say, what] = lrRule(p), on = p.status === "active", ask = p.status === "suggested", wait = p.status === "candidate", left = need - p.support;
    const line = on ? "In use on every new first email" : ask ? "You made this change enough times. Use it from now on?" : wait ? `${p.support} of ${need} matching edits. ${left === 1 ? "One more" : `${left} more`} and the agent asks to use it` : "Switched off. The agent ignores it";
    return `<article class="lr-c ${p.status}" data-pref="${p.id}"><header>${pic(LR_ICON[p.kind] || "memory", on ? "good" : p.status === "suggested" ? "you" : "")}<div><p>${say}</p><h3>${what}</h3></div>
        ${on || p.status === "disabled" ? `<button type="button" class="lr-sw" role="switch" aria-checked="${on}" data-st="${on ? "disabled" : "active"}" aria-label="Use this rule"><span>${on ? "On" : "Off"}</span><i></i></button>` : ""}</header>
      <p class="lr-state">${line}</p>${wait ? `<div class="lr-m" aria-hidden="true">${Array.from({ length: need }, (_, i) => `<i class="${i < p.support ? "on" : ""}"></i>`).join("")}</div>` : ""}
      <div class="lr-why">${from(p)}${p.waiting ? `<a class="lr-warn" href="#/approvals">${icon("mail", "sm")}${plural(p.waiting, "waiting email")} still ${p.waiting === 1 ? "has" : "have"} it</a>` : ""}</div>
      <footer>${ask ? `<button class="btn k3 primary" data-st="active">${icon("check")}Use this rule</button><button class="btn k3" data-st="disabled">Not now</button>` : wait ? '<button class="btn k3" data-st="active">Use it now</button>' : ""}
        <button class="btn k3" data-try>${icon("mail")}See it on an email</button>${p.kind === "subject_case" ? "" : `<button class="btn k3" data-edit>${icon("edit")}Change</button>`}
        <button class="btn k3 lr-del" data-del aria-label="Remove this rule">${icon("trash")}Remove</button></footer></article>`; };
  const edited = d.history.map((h, i) => [h, i]).filter(([h]) => h.edited), same = d.history.filter((h) => !h.edited);
  main.innerHTML = page(head("Learning & memory", "The agent learns from the changes you make to its emails. You choose which rules it follows.",
    `<button class="btn k3 primary" id="add-pref">${icon("plus")}Teach a rule</button>`), `${lrTabs("")}<div class="lr">
    <section class="lr-path" aria-label="How the agent learns"><ol>${stop("var(--pipe)", pic("mail", st.approved ? "good" : "", { size: "big" }), st.approved, `${st.approved === 1 ? "email" : "emails"} you approved`, "lr-hist")}${stop("var(--pipe)", pic("edit", "", { size: "big" }), st.edited, "you changed first", "lr-hist")}${stop("var(--pipe)", pic("memory", active ? "good" : "", { size: "big" }), active, `${active === 1 ? "rule" : "rules"} in use`, "lr-rules")}</ol>
      <p>${asks ? `<b>${plural(asks, "rule")} ${asks === 1 ? "is" : "are"} waiting for your yes.</b> ` : ""}Make the same change in ${need} emails and the agent suggests a rule. You decide if it is used.</p></section>
    <div class="lr-g"><div class="lr-col"><section id="lr-rules"><h2>${prefs.length ? "Rules" : "No rules yet"}</h2>${prefs.length ? `<div class="lr-cs">${prefs.map(card).join("")}</div>`
      : `<div class="lr-none">${pic("edit")}<div><b>Change an email before you approve it</b><p>That is how the agent learns. You can also teach a rule yourself.</p></div></div>`}</section>
      <section id="lr-hist"><h2>Emails you approved</h2><div class="lr-cs">${edited.map(([h, i]) => `<article class="lr-h"><header>${face({ name: h.company }, "avatar")}<div><h3>${esc(h.company)}</h3><p>${relTime(h.approved_at)}, ${h.words_before} words to ${h.words_after}</p></div><button class="btn k3" data-diff="${i}" aria-expanded="false" aria-controls="diff-${i}">See your change</button></header>
          ${h.observations.length ? `<ul>${h.observations.map((o) => `<li>${icon("check", "sm")}<span>${lrSaw(o)}</span></li>`).join("")}</ul>` : ""}<div class="lr-paper" id="diff-${i}" hidden><div class="lr-body">${wordDiff(h.original_body, h.body)}</div></div></article>`).join("")}
        ${same.length ? `<article class="lr-h same"><header>${pic("tick")}<div><h3>${plural(same.length, "email")} approved as written</h3><p>No changes, so nothing to learn</p></div></header><div class="lr-who">${same.map((h) => `<span>${face({ name: h.company }, "avatar")}${esc(h.company)}</span>`).join("")}</div></article>` : ""}
        ${d.history.length ? "" : `<div class="lr-none">${pic("mail")}<div><b>Nothing approved yet</b><p><a class="link" href="#/approvals">Review the waiting emails</a> and they show up here.</p></div></div>`}</div></section></div>
      <section class="lr-try" id="lr-try"><h2>See it on a real email</h2><p class="lr-hint">Only a preview. Nothing is saved or sent.</p><div id="lp"></div></section></div>
    ${prefs.length || st.observations ? `<div class="lr-end"><div><b>Start over</b><p>Removes every rule and everything learned from your edits. Your emails stay.</p></div><button class="btn k3 danger" id="reset">Forget everything</button></div>` : ""}</div>`);
  const again = async (msg, undo) => { toast(msg, "ok", undo); if (location.hash.startsWith("#/learning")) await pageLearning(main); };
  wireLrTabs(main);
  const setPref = (pid, status) => api("PUT", `/api/preferences/${pid}`, { status }), get = (el) => prefs.find((x) => x.id === +el.closest("[data-pref]").dataset.pref);
  const goTo = (id) => $(`#${id}`)?.scrollIntoView({ behavior: animateOK() ? "smooth" : "auto", block: "start" });
  $$("[data-to]", main).forEach((b) => b.onclick = () => goTo(b.dataset.to));
  $$("[data-diff]", main).forEach((b) => b.onclick = () => { const box = $(`#diff-${b.dataset.diff}`), open = box.hidden; box.hidden = !open; b.setAttribute("aria-expanded", open); b.textContent = open ? "Hide your change" : "See your change"; });
  const ready = learnPreview($("#lp"), prefs);
  $$("[data-try]", main).forEach((b) => b.onclick = async () => { const show = await ready; if (show) await show(get(b)); goTo("lr-try"); });
  // every change can be undone, back to exactly what the rule was before
  $$("[data-st]", main).forEach((b) => b.onclick = async () => {
    const p = get(b), v = b.dataset.st, was = p.status; b.disabled = true;
    if (b.matches(".lr-sw")) { b.setAttribute("aria-checked", v === "active"); b.firstElementChild.textContent = v === "active" ? "On" : "Off"; if (animateOK()) await new Promise((ok) => setTimeout(ok, 220)); }  // let the switch slide first
    try { await setPref(p.id, v); } catch (e) { toast(e.message, "error"); return pageLearning(main); }
    await again(v === "active" ? "Rule on. New first emails follow it" : was === "suggested" ? "Set aside. The agent won't use it" : "Rule off. The agent ignores it", { label: "Undo", undo: async () => { await setPref(p.id, was); await again("Back to how it was"); } });
  });
  $$("[data-del]", main).forEach((b) => b.onclick = () => { const p = get(b), was = p.status; return modal({ title: "Remove this rule?", desc: "The agent stops using it and won't learn it again from old edits. You can undo this right after.", danger: true, confirm: "Remove",
    onConfirm: async () => { await api("DELETE", `/api/preferences/${p.id}`); again("Rule removed", { label: "Undo", undo: async () => { await setPref(p.id, was); await again("The rule is back"); } }); } }); });
  $$("[data-edit]", main).forEach((b) => b.onclick = () => ruleForm(get(b), again));
  $("#add-pref").onclick = () => ruleForm(null, again);
  if ($("#reset")) $("#reset").onclick = () => modal({ title: "Forget everything?", desc: "This deletes every rule, the ones you taught too, and everything learned from your edits. Your emails are not touched. This can't be undone.", danger: true, confirm: "Forget everything",
    onConfirm: async () => { await api("POST", "/api/learning/reset"); again("Memory cleared"); } });
  state.live = null;
}
