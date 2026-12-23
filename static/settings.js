/* Settings: four short sections instead of one long form. Every choice shows what it does before it is saved: the rules
   on the companies already checked, the reminders as dates, the call times as a day. One bar saves everything. */
"use strict";

const ST_TABS = [["fit", "Good fit", "target"], ["emails", "Emails", "mail"], ["calls", "Calls", "calendar"], ["approvals", "Safety", "shield"]];
const ST_RULE_IC = { b2b_saas: "globe", funding: "news", enterprise: "company", compliance_pressure: "shield", expansion: "upload", hiring: "person" };
const ST_STAGES = ["Seed", "Series A", "Series B", "Series C", "Series D", "Series E"];
const ST_SAY = { qualified: "Good fit", disqualified: "Not a fit", needs_review: "You decide" };
const stCopy = (x) => JSON.parse(JSON.stringify(x));
const stSame = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// a number you can press up or down, or type
const stStep = (id, label, help, v, min, max, step, unit) => `<div class="st-num"><div><label for="${id}">${label}</label><p id="${id}-h">${help}</p></div>
  <div class="st-n"><button type="button" class="key" data-by="${-step}" data-for="${id}" aria-label="${label}: less">${icon("minus", "sm")}</button><span><input id="${id}" type="number" inputmode="numeric" min="${min}" max="${max}" step="1" value="${v}" aria-describedby="${id}-h"><small data-u="${unit}">${v === 1 ? unit.replace(/s$/, "") : unit}</small></span><button type="button" class="key" data-by="${step}" data-for="${id}" aria-label="${label}: more">${icon("plus", "sm")}</button></div></div>`;

async function pageSettings(main, r = { query: {} }) {
  const [s, trust, learned] = await Promise.all([api("GET", "/api/settings"), api("GET", "/api/trust").catch(() => null), api("GET", "/api/learning").catch(() => null)]);
  const cats = s.signal_categories, CT = ["test_inbox_on", "test_inbox", "max_per_person", "ask_below"], pick = (x) => stCopy({ rubric: { review_unknown_share: 0.4, ask_from: 40, ...x.rubric }, contact_rubric: x.contact_rubric, sender_name: x.sender_name, scheduling: x.scheduling, follow_ups: { days: x.follow_ups?.days || [] },
    controls: Object.fromEntries(CT.map((k) => [k, x.controls?.[k]])), competitors: x.competitors || [], product_facts: x.product_facts || [] });
  let ptimer = null, pseq = 0, saved = pick(s), cur = pick(s), tab = ST_TABS.some(([k]) => k === r.query.tab) ? r.query.tab : "fit", base = null, seq = 0, timer = null;
  const open = new Set();
  const sign = (learned?.preferences || []).find((p) => p.kind === "sign_off" && p.status === "active")?.value || "Best,\n{sender}";

  // ---- what is different from what is saved, in words
  const changes = () => {
    const out = [], A = saved.rubric, B = cur.rubric, add = (part, what, from, to) => out.push({ part, what, from, to });
    if (A.threshold !== B.threshold) add("fit", "Pass mark", A.threshold, B.threshold);
    if (A.review_unknown_share !== B.review_unknown_share) add("fit", "When to ask you", pct(A.review_unknown_share), pct(B.review_unknown_share));
    if (A.ask_from !== B.ask_from) add("fit", "Close calls from", A.ask_from, B.ask_from);
    if (saved.contact_rubric.threshold !== cur.contact_rubric.threshold) add("fit", "Pass mark for a person", saved.contact_rubric.threshold, cur.contact_rubric.threshold);
    cur.contact_rubric.criteria.forEach((c, i) => { const o = saved.contact_rubric.criteria[i]; if (o.weight !== c.weight) add("fit", c.label, o.weight, c.weight); });
    if (!stSame(saved.competitors, cur.competitors)) add("fit", "Competitors", saved.competitors.length, cur.competitors.length);
    if (!stSame(saved.follow_ups.days, cur.follow_ups.days)) add("emails", "Follow-up days", saved.follow_ups.days.join(", ") || "none", cur.follow_ups.days.join(", ") || "none");
    if (!stSame(saved.product_facts, cur.product_facts)) add("emails", "What it may say about Sprinto");
    const C = saved.controls, D = cur.controls;
    if (C.test_inbox_on !== D.test_inbox_on) add("approvals", "Test inbox", C.test_inbox_on ? "on" : "off", D.test_inbox_on ? "on" : "off");
    if (C.test_inbox !== D.test_inbox) add("approvals", "Test address", C.test_inbox || "none", D.test_inbox || "none");
    if (C.max_per_person !== D.max_per_person) add("approvals", "Emails per person", C.max_per_person, D.max_per_person);
    if (C.ask_below !== D.ask_below) add("approvals", "Ask me below", `${C.ask_below}%`, `${D.ask_below}%`);
    const old = new Map(A.criteria.map((c) => [c.id, c]));
    B.criteria.forEach((c) => { const o = old.get(c.id); if (!o) add("fit", `New rule: ${c.label || "no name yet"}`); else if (!stSame(o, c)) { if (o.weight !== c.weight && stSame({ ...o, weight: 0 }, { ...c, weight: 0 })) add("fit", `Weight of ${c.label}`, o.weight, c.weight); else add("fit", `Rule: ${c.label}`); } old.delete(c.id); });
    old.forEach((c) => add("fit", `Removed: ${c.label}`));
    if (saved.sender_name !== cur.sender_name) add("emails", "Name", saved.sender_name, cur.sender_name || "empty");
    const nums = [["calls", "scheduling", "buffer_minutes", "Time between calls", "min"], ["calls", "scheduling", "min_lead_hours", "Shortest notice", "h"], ["calls", "scheduling", "horizon_days", "Days to look ahead", ""]];
    nums.forEach(([part, g, k, what, u]) => { if (saved[g][k] !== cur[g][k]) add(part, what, saved[g][k], `${cur[g][k]}${u ? ` ${u}` : ""}`); });
    return out;
  };
  const problem = () => {
    if (!cur.sender_name.trim()) return ["emails", "Add the name that signs your emails"];
    if (!cur.rubric.criteria.length) return ["fit", "Keep at least one rule"];
    if (cur.rubric.criteria.some((c) => !c.label.trim())) return ["fit", "Give every rule a name"];
    if (cur.rubric.criteria.reduce((a, c) => a + c.weight, 0) <= 0) return ["fit", "At least one rule must count towards the score"];
    if (cur.contact_rubric.criteria.reduce((a, c) => a + c.weight, 0) <= 0) return ["fit", "At least one rule for the person must count"];
    if (cur.rubric.ask_from > cur.rubric.threshold) return ["fit", "Close calls must start below the pass mark"];
    if (cur.follow_ups.days.some((d, i, a) => i && d <= a[i - 1])) return ["emails", "Each follow-up must come later than the one before"];
    if (!cur.product_facts.some((x) => x.trim())) return ["emails", "Keep at least one thing the agent may say"];
    if (cur.controls.test_inbox_on && !/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(cur.controls.test_inbox.trim())) return ["approvals", "Add the address of your test inbox"];
    return null;
  };

  const say = { fit: () => `${cur.rubric.threshold} points to pass`, emails: () => cur.sender_name.trim() || "No name yet", calls: () => `${cur.scheduling.buffer_minutes} min apart`, approvals: () => state.meta?.paused ? "Paused" : cur.controls.test_inbox_on ? "Test inbox on" : "You approve all" };
  main.innerHTML = page(head("Settings", "How the agents choose companies, write to them and book calls."), `<div class="st">
    <div class="st-tabs" role="tablist" aria-label="Settings">${ST_TABS.map(([k, l, ic]) => `<button type="button" role="tab" id="st-t-${k}" data-tab="${k}" aria-controls="st-p" class="st-tab">${pic(ic)}<span><b>${l}</b><small></small></span><i class="st-dot" hidden></i></button>`).join("")}</div>
    <div id="st-p" role="tabpanel"></div>
    <div class="st-bar" id="st-bar" role="region" aria-label="Unsaved changes" hidden></div></div>`);
  const P = $("#st-p", main), bar = $("#st-bar", main);

  const refresh = () => {
    if (!P.isConnected) return;
    const list = changes(), bad = problem();
    state.dirty = list.length > 0; state.dirtySay = "You changed some settings and have not saved them. Leaving puts them back.";
    ST_TABS.forEach(([k]) => { const b = $(`#st-t-${k}`, main); b.setAttribute("aria-selected", k === tab); b.tabIndex = k === tab ? 0 : -1; $("small", b).textContent = say[k](); const n = list.filter((c) => c.part === k).length, d = $(".st-dot", b); d.hidden = !n; b.title = n ? `${plural(n, "change")} not saved` : ""; });
    bar.hidden = !list.length;
    if (!list.length) return;
    const chip = (c) => `<span class="st-chg">${esc(c.what)}${c.to !== undefined ? ` <s>${esc(c.from)}</s> <b>${esc(c.to)}</b>` : ""}</span>`;
    const html = `<div class="st-what"><b>${plural(list.length, "change")} not saved</b><div>${list.slice(0, 2).map(chip).join("")}${list.length > 2 ? `<span class="st-chg">and ${list.length - 2} more</span>` : ""}</div>${bad ? `<p class="error-text">${bad[1]}</p>` : ""}</div>`;
    if (!$(".st-act", bar)) {
      bar.innerHTML = `<div></div><div class="st-act"><button type="button" class="btn k3" id="st-undo">Undo changes</button><button type="button" class="btn k3 primary" id="st-save">${icon("check")}Save changes</button></div>`;
      $("#st-undo", bar).onclick = () => { cur = stCopy(saved); draw(); };
      $("#st-save", bar).onclick = (e) => save(e.currentTarget);
    }
    bar.firstElementChild.outerHTML = html;
    $("#st-save", bar).disabled = !!bad;
  };
  const put = async (next) => { const body = {}; for (const k of ["rubric", "contact_rubric", "sender_name", "scheduling", "follow_ups", "controls", "competitors", "product_facts"]) if (!stSame(next[k], saved[k])) body[k] = next[k]; const x = pick(await api("PUT", "/api/settings", body)); refreshMeta(); return x; };
  const save = (btn) => withBusy(btn, async () => {
    const before = stCopy(saved), rules = !stSame(cur.rubric, saved.rubric), who = !stSame(cur.contact_rubric, saved.contact_rubric);
    saved = await put(cur); cur = stCopy(saved); state.dirty = false; base = null;
    toast(rules ? "Saved. New companies are checked with these rules" : who ? "Saved. The next people found are scored with these rules" : "Saved", "ok", { label: "Undo", undo: async () => { saved = await put(before); cur = stCopy(saved); base = null; toast("Back to how it was"); if (P.isConnected) draw(); } });
    draw();
  });

  // ---------------------------------------------------------------- 1. who is a good fit
  const share = (c, set = cur.rubric.criteria) => { const t = set.reduce((a, x) => a + x.weight, 0); return t ? Math.round((100 * c.weight) / t) : 0; };
  const scale = () => Math.max(50, ...cur.rubric.criteria.map((c) => c.weight));
  const proof = (c) => c.stages ? c.stages.join(", ") : (c.signals || []).filter((k) => cats[k]).map((k) => cats[k]).join(", ");
  const askSay = (v) => v <= 0 ? "Every company below the pass mark comes to you." : v >= 1 ? "Only when nothing at all could be checked." : `When ${pct(v)} or more of the score could not be checked, you decide instead of the agent.`;
  // one bar per rule on a shared start line. Rows stay in place while you slide, so the bars glide to their new length
  const graph = (sel = "#st-bars", set = cur.rubric.criteria) => {
    const box = $(sel, P); if (!box) return;
    const list = set.filter((c) => c.weight > 0), n = list.map((c) => share(c, set)), hi = Math.max(...n), lo = Math.min(...n), top = Math.max(1, hi);
    const key = list.map((c) => c.id).join("|");
    if (box.dataset.key !== key) { box.dataset.key = key; box.innerHTML = list.map(() => `<div class="wrow" role="listitem"><span class="wname"></span><span class="wtrack" aria-hidden="true"><i class="w-fill"></i></span><span class="wpct"></span></div>`).join(""); }
    list.forEach((c, i) => { const row = box.children[i], k = hi === lo ? "" : n[i] === hi ? "hi" : n[i] === lo ? "lo" : "";
      row.className = `wrow ${k}`; $(".wname", row).innerHTML = `${esc(c.label || "New rule")}${c.required ? "<em>required</em>" : ""}`; $(".wtrack", row).style.setProperty("--v", ((100 * n[i]) / top).toFixed(1));
      $(".wpct", row).innerHTML = `${k ? `<span class="wtag">${k === "hi" ? "Highest" : "Lowest"}</span>` : ""}<b>${n[i]}%</b>`; });
  };
  const outputs = () => {
    graph();
    const B = cur.rubric, m = scale();
    $("#thr", P).style.setProperty("--v", B.threshold);
    $("#unk", P).style.setProperty("--v", B.review_unknown_share * 100); $("#unk-say", P).textContent = askSay(B.review_unknown_share); $("#unk-v", P).textContent = pct(B.review_unknown_share); $("#ask-say", P).textContent = B.ask_from >= B.threshold ? "The agent decides every company it can score." : `From ${B.ask_from} to ${B.threshold - 1} points you decide. Below ${B.ask_from} the company is turned down.`;
    B.criteria.forEach((c) => { const el = $(`[data-rule="${CSS.escape(c.id)}"]`, P); if (!el) return; const i = $("[type=range]", el), n = share(c); i.max = m; i.style.setProperty("--v", (100 * c.weight) / m); i.setAttribute("aria-valuetext", `${n}% of the score`);
      $(".st-sh", el).innerHTML = c.weight ? `<b>${n}%</b> of the score` : "Not counted"; $("h3", el).textContent = c.label || "New rule"; $(".st-pf", el).textContent = proof(c) || "Open this rule and pick what counts as proof"; });
  };
  const result = (p) => {
    const box = $("#st-v", P); if (!box) return;
    const d = base ? p.qualified - base.qualified : 0;
    const word = { qualified: "Qualified", disqualified: "Not a fit", needs_review: "Review" };
    box.innerHTML = !p.researched ? "" : `<div class="st-vb"><b>${p.qualified}</b> of ${p.researched} researched companies would qualify <span class="st-vd ${d > 0 ? "up" : d < 0 ? "down" : ""}">${d ? `${d > 0 ? "+" : "-"}${Math.abs(d)} vs now (${base.qualified})` : "Same as now"}</span></div>
      <p>${p.needs_review} would go to review · ${p.disqualified} not a fit${p.changes ? ` · ${plural(p.changes, "company")} would change decision` : ""}. Estimated with the rules engine; nothing is saved until you press Save.</p>
      ${p.changes ? `<div class="st-vx">${p.examples.map((x) => `<a href="#/company/${x.id}"><b>${esc(x.name)}</b>${word[x.from]}${icon("arrow", "sm")}<b>${word[x.to]}</b></a>`).join("")}${p.changes > p.examples.length ? `<p>and ${p.changes - p.examples.length} more</p>` : ""}</div>` : ""}`;
  };
  const preview = (now) => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (!P.isConnected || tab !== "fit" || problem()?.[0] === "fit") return;
      const mine = ++seq;
      try {
        if (!base) base = await api("POST", "/api/settings/rubric/preview", { rubric: saved.rubric });
        const p = stSame(cur.rubric, saved.rubric) ? base : await api("POST", "/api/settings/rubric/preview", { rubric: cur.rubric });
        if (mine === seq && tab === "fit") result(p);
      } catch (e) { if (mine === seq && $("#st-v", P)) $("#st-v", P).innerHTML = `<p class="error-text">${esc(e.message)}</p>`; }
    }, now ? 0 : 160);
  };
  // the second rubric: who at the company gets the email. Scored by code from what Hunter.io returns
  const whoOut = () => {
    const R = cur.contact_rubric, m = Math.max(50, ...R.criteria.map((c) => c.weight));
    graph("#sw-bars", R.criteria); $("#sw-thr", P).style.setProperty("--v", R.threshold);
    R.criteria.forEach((c) => { const el = $(`[data-who="${c.id}"]`, P), i = $("input", el), n = share(c, R.criteria); i.max = m; i.style.setProperty("--v", (100 * c.weight) / m); i.setAttribute("aria-valuetext", `${n}% of the score`); $(".st-sh", el).innerHTML = c.weight ? `<b>${n}%</b> of the score` : "Not counted"; });
    clearTimeout(ptimer);
    ptimer = setTimeout(async () => {
      if (!P.isConnected || tab !== "fit" || problem()) return;
      const mine = ++pseq;
      try {
        const p = await api("POST", "/api/settings/contacts/preview", { rubric: R }), box = $("#sw-v", P); if (mine !== pseq || !box) return;
        box.innerHTML = `${p.found ? `<div class="st-vb"><b>${p.passing}</b> of ${p.found} people found so far reach the pass mark</div>` : ""}
          <p class="${p.wrong.length ? "st-warn" : ""}">${p.wrong.length ? `With these weights ${p.wrong.length} of ${p.total} practice cases go wrong, for example: ${esc(p.wrong[0].name.charAt(0).toLowerCase() + p.wrong[0].name.slice(1))}.` : `All ${p.total} practice cases pick the right person.`} <a class="link" href="#/learning?tab=tests">See the tests</a></p>`;
      } catch (e) { if (mine === pseq && $("#sw-v", P)) $("#sw-v", P).innerHTML = `<p class="error-text">${esc(e.message)}</p>`; }
    }, 160);
  };
  const ADDRESS = [["tick", "Verified by Hunter.io", "Used, and marked Verified"], ["question", "Not verified", "Used, but marked so you can check it"], ["alert", "Does not work, or belongs to another company", "Never used"]];
  const whoCard = () => { const R = cur.contact_rubric, on = open.has("who");
    return `<section class="st-card st-graph st-who" aria-labelledby="sw-h"><h2 id="sw-h">What each rule for the person is worth</h2><p class="st-sub">Hunter.io finds the people at a company that passed. Each one is scored on these six rules before anybody gets an email.</p>
        <div class="wbars" id="sw-bars" role="list" aria-label="Share of the score for each rule about the person"></div><div class="st-v" id="sw-v" aria-live="polite"></div>
        <button type="button" class="btn k3" id="sw-ed" aria-expanded="${on}" aria-controls="sw-w">${icon(on ? "x" : "edit")}${on ? "Close" : "Change the weights"}</button>
        <div class="sw-w" id="sw-w"${on ? "" : " hidden"}>${R.criteria.map((c) => `<div class="sw-r" data-who="${c.id}"><div><b>${esc(c.label)}</b><p>${esc(c.description)}</p></div><div class="st-w"><input type="range" class="st-range" min="0" step="1" max="50" value="${c.weight}" aria-label="How much ${esc(c.label)} counts"><span class="st-sh"></span></div></div>`).join("")}</div></section>
      <section class="st-card st-mk"><header><div><h2>Pass mark for the person</h2><p>Nobody below this is chosen. They are kept as a backup, and you decide.</p></div>
          <div class="st-pass"><input class="key" type="number" id="sw-n" inputmode="numeric" min="0" max="100" value="${R.threshold}" aria-label="Pass mark for the person in points"><span>of 100 points</span></div></header>
        <div class="st-mark"><input type="range" class="st-range big" id="sw-thr" min="0" max="100" step="1" value="${R.threshold}" aria-label="Pass mark for the person"></div>
        <div class="sw-two"><div><h3>Who is looked for first</h3><ol class="sw-steps">${s.contact_steps.map((x) => `<li>${esc(x)}</li>`).join("")}</ol><p>Under 50 people, the founder comes first.</p></div>
          <div><h3>Which address may be used</h3><ul class="sw-addr">${ADDRESS.map(([ic, a, b]) => `<li>${pic(ic)}<div><b>${a}</b><span>${b}</span></div></li>`).join("")}</ul></div></div></section>`; };
  const wireWho = () => {
    const R = cur.contact_rubric, go = () => { whoOut(); refresh(); };
    const mark = (v) => { v = Math.max(0, Math.min(100, Math.round(+v || 0))); R.threshold = v; $("#sw-thr", P).value = v; if (document.activeElement !== $("#sw-n", P)) $("#sw-n", P).value = v; go(); };
    $("#sw-thr", P).oninput = (e) => mark(e.target.value);
    $("#sw-n", P).oninput = (e) => e.target.value !== "" && mark(e.target.value); $("#sw-n", P).onchange = $("#sw-n", P).onblur = (e) => { e.target.value = R.threshold; };
    R.criteria.forEach((c) => $(`[data-who="${c.id}"] input`, P).oninput = (e) => { c.weight = +e.target.value; go(); });
    $("#sw-ed", P).onclick = (e) => { const on = !open.has("who"); on ? open.add("who") : open.delete("who"); $("#sw-w", P).hidden = !on; e.currentTarget.setAttribute("aria-expanded", on); e.currentTarget.innerHTML = `${icon(on ? "x" : "edit")}${on ? "Close" : "Change the weights"}`; };
    whoOut();
  };
  const touched = () => { outputs(); refresh(); preview(); };
  const ruleCard = (c) => { const on = open.has(c.id);
    return `<article class="st-rule" data-rule="${esc(c.id)}"><div class="st-r1">${pic(ST_RULE_IC[c.id] || "memory")}<div class="st-rn"><h3></h3><p class="st-pf"></p></div>
        <div class="st-w"><input type="range" class="st-range" min="0" step="1" max="${scale()}" value="${c.weight}" aria-label="How much ${esc(c.label || "this rule")} counts"><span class="st-sh"></span></div>
        <button type="button" class="lr-sw st-must" role="switch" aria-checked="${!!c.required}"><span>Must have</span><i></i></button>
        <button type="button" class="btn k3 st-ed" aria-expanded="${on}">${icon(on ? "x" : "edit")}${on ? "Close" : "Edit"}</button></div>
      ${on ? `<div class="st-r2"><div class="field"><label for="n-${esc(c.id)}">Name</label><input class="input" id="n-${esc(c.id)}" data-name value="${esc(c.label)}" maxlength="80"></div>
        ${c.stages ? `<div class="st-pr"><b>Funding rounds that count</b><div>${[...new Set([...ST_STAGES, ...c.stages])].map((x) => `<button type="button" class="st-chip" aria-pressed="${c.stages.includes(x)}" data-stage="${esc(x)}">${icon("check", "sm")}${esc(x)}</button>`).join("")}</div></div>`
          : `<div class="st-pr"><b>What counts as proof (pick at least one)</b><div>${Object.entries(cats).filter(([k]) => k !== "product" && !(c.dampeners || []).includes(k)).map(([k, l]) => `<button type="button" class="st-chip" aria-pressed="${(c.signals || []).includes(k)}" data-sig="${k}">${icon("check", "sm")}${esc(l)}</button>`).join("")}</div>${(c.dampeners || []).length ? "<p>Counts half when the company already has its own compliance team.</p>" : ""}</div>`}
        <div class="st-r3"><button type="button" class="btn k3 danger" data-rm>${icon("trash")}Remove this rule</button></div></div>` : ""}</article>`; };
  const rules = () => {
    $("#st-rules", P).innerHTML = cur.rubric.criteria.map(ruleCard).join("");
    cur.rubric.criteria.forEach((c) => {
      const el = $(`[data-rule="${CSS.escape(c.id)}"]`, P), again = (sel) => { rules(); touched(); const n = $(`[data-rule="${CSS.escape(c.id)}"]`, P); if (n && sel) $(sel, n)?.focus({ preventScroll: true }); };
      $("[type=range]", el).oninput = (e) => { c.weight = +e.target.value; touched(); };
      $(".st-must", el).onclick = (e) => { c.required = !c.required; e.currentTarget.setAttribute("aria-checked", c.required); touched(); };
      $(".st-ed", el).onclick = () => { open.has(c.id) ? open.delete(c.id) : open.add(c.id); again(".st-ed"); };
      if (!open.has(c.id)) return;
      $("[data-name]", el).oninput = (e) => { c.label = e.target.value; touched(); };
      $$("[data-sig]", el).forEach((b) => b.onclick = () => { const k = b.dataset.sig, a = c.signals || []; c.signals = a.includes(k) ? a.filter((x) => x !== k) : [...a, k]; b.setAttribute("aria-pressed", c.signals.includes(k)); touched(); });
      $$("[data-stage]", el).forEach((b) => b.onclick = () => { const k = b.dataset.stage; c.stages = c.stages.includes(k) ? c.stages.filter((x) => x !== k) : [...c.stages, k]; b.setAttribute("aria-pressed", c.stages.includes(k)); touched(); });
      $("[data-rm]", el).onclick = () => { cur.rubric.criteria = cur.rubric.criteria.filter((x) => x !== c); open.delete(c.id); rules(); touched(); $("#st-add", P).focus({ preventScroll: true }); };
    });
    outputs();
  };
  const fit = () => {
    const B = cur.rubric;
    P.innerHTML = `<section class="st-card st-graph" aria-labelledby="st-gh"><h2 id="st-gh">What each rule for the company is worth</h2>
        <div class="wbars" id="st-bars" role="list" aria-label="Share of the score for each rule"></div><div class="st-v" id="st-v" aria-live="polite"></div></section>
      <section class="st-card st-mk"><header><div><h2>Pass mark for the company</h2><p>A company needs at least this many points to pass.</p></div>
          <div class="st-pass"><input class="key" type="number" id="thr-n" inputmode="numeric" min="0" max="100" value="${B.threshold}" aria-label="Pass mark in points"><span>of 100 points</span></div></header>
        <div class="st-mark"><input type="range" class="st-range big" id="thr" min="0" max="100" step="1" value="${B.threshold}" aria-label="Pass mark"></div></section>
      ${whoCard()}
      <section class="st-sec"><header><div><h2>Your company rules</h2><p>Slide a rule to make it count for more. A must-have turns a company down on a clear no, whatever it scores.</p></div><button type="button" class="btn k3" id="st-add">${icon("plus")}Add a rule</button></header>
        <div id="st-rules" class="st-rules"></div></section>
      <section class="st-card st-ask"><header>${pic("question")}<div><h2>When the agent should ask you</h2><p id="unk-say"></p></div><b id="unk-v"></b></header><input type="range" class="st-range" id="unk" min="0" max="1" step="0.05" value="${B.review_unknown_share}" aria-label="Share of the score that could not be checked">
          <div class="st-nums">${stStep("af", "Close calls", "", B.ask_from, 0, 100, 5, "points")}</div></section>
      <section class="st-card"><header>${pic("shield")}<div><h2>Competitors to leave out</h2><p>Companies that sell what you sell are never added.</p></div></header><div class="pv-chips" id="st-comp"></div>
          <form class="pv-addc" id="st-comp-f"><input class="input" id="st-comp-i" maxlength="60" placeholder="Add a name" aria-label="Competitor name"><button class="btn k3" type="submit">${icon("plus")}Add</button></form></section>
      <div class="st-end"><div><b>Start again</b><p>Puts back the company and person rules Sprinto came with. Your other settings stay.</p></div><button type="button" class="btn k3 danger" id="st-reset">Reset the rules</button></div>`;
    const mark = (v) => { v = Math.max(0, Math.min(100, Math.round(+v || 0))); B.threshold = v; $("#thr", P).value = v; if (document.activeElement !== $("#thr-n", P)) $("#thr-n", P).value = v; touched(); };
    $("#thr", P).oninput = (e) => mark(e.target.value);
    $("#thr-n", P).oninput = (e) => e.target.value !== "" && mark(e.target.value); $("#thr-n", P).onchange = $("#thr-n", P).onblur = (e) => { e.target.value = B.threshold; };
    $("#unk", P).oninput = (e) => { B.review_unknown_share = Math.round(e.target.value * 100) / 100; touched(); };
    $("#af-h", P).id = "ask-say"; $("#af", P).setAttribute("aria-describedby", "ask-say"); wire({ af: ["rubric", "ask_from"] }, () => { outputs(); preview(); });
    const comp = () => { const list = cur.competitors; $("#st-comp", P).innerHTML = list.map((n, i) => `<span class="st-chip">${esc(n)}<button type="button" aria-label="Remove ${esc(n)}" data-cx="${i}">${icon("x", "sm")}</button></span>`).join("") || '<p class="pv-say">No names yet.</p>'; $$("[data-cx]", P).forEach((b) => b.onclick = () => { list.splice(+b.dataset.cx, 1); comp(); refresh(); }); };
    comp(); $("#st-comp-f", P).onsubmit = (e) => { e.preventDefault(); const i = $("#st-comp-i", P), v = i.value.trim(); if (v && !cur.competitors.some((x) => x.toLowerCase() === v.toLowerCase())) { cur.competitors.push(v); comp(); refresh(); } i.value = ""; i.focus(); };
    $("#st-add", P).onclick = () => { const id = `custom_${Date.now() % 1e8}`; B.criteria.push({ id, label: "", weight: 10, required: false, signals: [] }); open.add(id); rules(); touched(); const n = $(`[data-rule="${id}"] [data-name]`, P); n.focus({ preventScroll: true }); n.scrollIntoView({ behavior: animateOK() ? "smooth" : "auto", block: "center" }); };
    $("#st-reset", P).onclick = () => modal({ title: "Reset the rules?", desc: "Your own rules, weights and pass mark are replaced with the ones Sprinto came with. This can't be undone.", confirm: "Reset the rules", danger: true, onConfirm: async () => { const x = await api("POST", "/api/settings/rubric/reset"); saved.rubric = pick({ rubric: x.rubric }).rubric; cur.rubric = stCopy(saved.rubric); saved.contact_rubric = x.contact_rubric; cur.contact_rubric = stCopy(x.contact_rubric); base = null; open.clear(); toast("Rules reset"); draw(); } });
    rules(); wireWho(); preview(true);
  };

  // ---------------------------------------------------------------- numbers with a press or by typing
  const slot = (g) => g === "days" ? cur.follow_ups.days : cur[g];
  const wire = (map, after) => {
    const set = (id, v) => { const el = $(`#${id}`, P), [g, k] = map[id]; v = Math.max(+el.min, Math.min(+el.max, Math.round(v))); slot(g)[k] = v; if (document.activeElement !== el) el.value = v; const u = el.nextElementSibling; u.textContent = v === 1 ? u.dataset.u.replace(/s$/, "") : u.dataset.u; $$(`[data-for="${id}"]`, P).forEach((b) => b.disabled = +b.dataset.by < 0 ? v <= +el.min : v >= +el.max); after(); refresh(); };
    Object.keys(map).forEach((id) => { const el = $(`#${id}`, P); el.oninput = () => el.value !== "" && set(id, +el.value); el.onchange = el.onblur = () => { el.value = slot(map[id][0])[map[id][1]]; };
      $$(`[data-for="${id}"]`, P).forEach((b) => { b.disabled = +b.dataset.by < 0 ? +el.value <= +el.min : +el.value >= +el.max; b.onclick = () => { const by = +b.dataset.by, at = slot(map[id][0])[map[id][1]]; set(id, by > 0 ? (Math.floor(at / by) + 1) * by : (Math.ceil(at / -by) - 1) * -by); }; }); });
    after();
  };

  // ---------------------------------------------------------------- 2. emails
  const emails = () => {
    P.innerHTML = `<section class="st-card"><header>${pic("pen")}<div><h2>Who signs your emails</h2><p>The name at the end of every email. Emails already waiting keep the name they have.</p></div></header>
        <div class="st-two"><div class="field"><label for="sn">Name</label><input id="sn" class="input" maxlength="80" autocomplete="off" value="${esc(cur.sender_name)}"><a class="link" href="#/learning">Change the words of the sign-off in Learning</a></div>
          <div class="st-paper" aria-live="polite"><i></i><i></i><i></i><p id="st-sign"></p></div></div></section>
      <section class="st-card"><header>${pic("mailclock")}<div><h2>If nobody answers</h2><p>Sprinto reminds you, and sends a follow-up only after you approve it.</p></div></header>
        <div class="st-two wide"><div><div class="st-nums" id="fu-days"></div><div class="pv-yn"><button type="button" class="btn k3" id="fu-add">${icon("plus")}Add a follow-up</button><button type="button" class="btn k3" id="fu-rm">${icon("minus")}Remove the last</button></div></div><ol class="st-time" id="st-time" aria-live="polite"></ol></div></section>
      <section class="st-card"><header>${pic("doc")}<div><h2>What the agent may say about Sprinto</h2><p>It says nothing else about the product. The first line introduces Sprinto in every first email.</p></div></header><div class="pv-fl" id="st-facts"></div><button type="button" class="btn k3" id="st-fact-add">${icon("plus")}Add a line</button>
          <p class="pv-say">${icon("shield", "sm")}Prices, discounts, guarantees and percentages are always stopped, even if they are written here.</p></section>`;
    const signs = () => { $("#st-sign", P).textContent = sign.replace("{sender}", cur.sender_name.trim() || "Your name"); };
    $("#sn", P).oninput = (e) => { cur.sender_name = e.target.value; signs(); refresh(); }; signs();
    const timeline = () => {
      const days = cur.follow_ups.days, rows = [["send", "First email", "If you send it today", 0]], date = (n) => { let d = new Date(); while (n > 0) { d = new Date(d.getTime() + 864e5); if (d.getDay() % 6) n--; } return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }); };
      days.forEach((n, i) => rows.push(["mailclock", days.length === 1 ? "Follow-up" : `Follow-up ${i + 1}`, `${plural(n, "working day")} after the first`, n]));
      $("#st-time", P).innerHTML = rows.map(([ic, t, s, n]) => `<li>${pic(ic)}<div><b>${t}</b><small>${s}</small></div><time>${date(n)}</time></li>`).join("") + `<li>${pic("stop")}<div><b>${days.length ? "Sprinto stops" : "No follow-ups"}</b><small>${days.length ? "No more reminders for this company" : "You are never reminded"}</small></div></li>`;
    };
    const steps = () => {
      const days = cur.follow_ups.days;
      $("#fu-days", P).innerHTML = days.map((n, i) => stStep(`fu${i}`, `Follow-up ${i + 1}`, "Working days after the first email", n, 1, 150, 1, "days")).join("") || '<p class="pv-say">Sprinto never reminds you.</p>';
      $("#fu-add", P).disabled = days.length >= 5; $("#fu-rm", P).disabled = !days.length;
      wire(Object.fromEntries(days.map((_, i) => [`fu${i}`, ["days", i]])), timeline);
    };
    $("#fu-add", P).onclick = () => { const d = cur.follow_ups.days; d.push(d.length ? Math.min(150, d[d.length - 1] + 7) : 3); steps(); refresh(); };
    $("#fu-rm", P).onclick = () => { cur.follow_ups.days.pop(); steps(); refresh(); };
    steps();
    const facts = () => { const list = cur.product_facts, host = $("#st-facts", P);
      host.innerHTML = list.map((t, i) => `<div class="pv-f"><b>${i + 1}</b><textarea class="textarea" rows="2" maxlength="300" data-fa="${i}" aria-label="Line ${i + 1}">${esc(t.replace(/\{frameworks\}/g, "[their frameworks]"))}</textarea><button type="button" class="btn k3 icon" aria-label="Remove line ${i + 1}" data-fx="${i}"${list.length < 2 ? " disabled" : ""}>${icon("trash", "sm")}</button></div>`).join("");
      $$("[data-fa]", host).forEach((x) => x.oninput = () => { list[+x.dataset.fa] = x.value.replace(/\[their frameworks\]/g, "{frameworks}"); refresh(); });
      $$("[data-fx]", host).forEach((x) => x.onclick = () => { list.splice(+x.dataset.fx, 1); facts(); refresh(); }); };
    facts(); $("#st-fact-add", P).onclick = () => { cur.product_facts.push(""); facts(); refresh(); $$("[data-fa]", P).pop().focus(); };
  };

  // ---------------------------------------------------------------- 3. calls
  const calls = () => {
    P.innerHTML = `<section class="st-card"><header>${pic("calendar")}<div><h2>When calls can be booked</h2><p>The agent only offers times that keep to these.</p></div></header>
        <div class="st-nums">${stStep("buf", "Free time between calls", "So no two calls touch", cur.scheduling.buffer_minutes, 5, 120, 5, "min")}${stStep("lead", "Shortest notice", "Nobody can book sooner than this", cur.scheduling.min_lead_hours, 0, 72, 1, "hours")}${stStep("hz", "How far ahead to look", "Days searched for a free time", cur.scheduling.horizon_days, 1, 60, 1, "days")}</div></section>
      <section class="st-card"><header><div><h2 id="st-dayh"></h2><p id="st-early"></p></div></header><div class="st-day" id="st-day" aria-hidden="true"></div><div class="st-hours" aria-hidden="true">${[10, 12, 14, 16, 18].map((h) => `<span>${h}:00</span>`).join("")}</div>
        <ul class="st-fixed"><li>${icon("shield", "sm")}Always 30 minutes</li><li>${icon("shield", "sm")}Monday to Friday</li><li>${icon("shield", "sm")}10:00 to 18:00 IST</li></ul></section>`;
    wire({ buf: ["scheduling", "buffer_minutes"], lead: ["scheduling", "min_lead_hours"], hz: ["scheduling", "horizon_days"] }, () => {
      const c = cur.scheduling, at = []; for (let t = 0; t <= 450; t = Math.ceil((t + 30 + c.buffer_minutes) / 30) * 30) at.push(t);
      $("#st-dayh", P).textContent = `Up to ${plural(at.length, "call")} in a day`;
      $("#st-day", P).innerHTML = at.map((t) => `<i style="left:${(t / 480) * 100}%"><span>${String(10 + Math.floor(t / 60))}:${t % 60 ? "30" : "00"}</span></i>`).join("");
      // the first half-hour slot in working time that keeps the notice, on India's clock
      let x = new Date(Math.ceil((Date.now() + c.min_lead_hours * 36e5 + 198e5) / 18e5) * 18e5);
      for (let i = 0; i < 400; i++) { const m = x.getUTCHours() * 60 + x.getUTCMinutes(); if (x.getUTCDay() % 6 && m >= 600 && m <= 1050) break; x = new Date(x.getTime() + 18e5); }
      $("#st-early", P).textContent = `If someone asks now, the first possible time is ${x.toLocaleString("en-GB", { timeZone: "UTC", weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }).replace(" at ", ", ")} IST, if your calendar is free.`;
    });
  };

  // ---------------------------------------------------------------- 4. approval: always on, and how it is going
  const approvals = () => {
    const MIN = 10, t = trust;
    P.innerHTML = `<section class="st-card st-lock"><header>${pic("shield", "", { size: "big" })}<div><h2>Nothing is sent without your yes</h2><p>You read every email first. This is always on.</p></div></header></section>
      <section class="st-card"><header>${pic(state.meta?.paused ? "stop" : "tick")}<div><h2>Agent working</h2><p>${state.meta?.paused ? "Paused. Nothing new starts and nothing is sent." : "Switch it off to stop everything at once. Work waits where it is."}</p></div><button type="button" class="lr-sw" role="switch" id="st-pause" aria-checked="${!state.meta?.paused}" aria-label="Agent working"><span>${state.meta?.paused ? "Off" : "On"}</span><i></i></button></header></section>
      ${state.meta?.sends_to ? `<section class="st-card"><header>${pic("mailcheck")}<div><h2>Every email goes to ${esc(state.meta.sends_to)}</h2><p>This address is fixed in the code, so no email or invitation can reach a real prospect. Replies from it are matched to the right company.</p></div></header></section>` : `<section class="st-card"><header>${pic("mailcheck")}<div><h2>Test inbox</h2><p>${s.live_email ? "Try it for real without writing to a prospect: every email goes to this address instead." : "Used once real email is connected. Until then no email leaves Sprinto."}</p></div><button type="button" class="lr-sw" role="switch" id="st-ti" aria-checked="${cur.controls.test_inbox_on}" aria-label="Send everything to the test inbox"><span>${cur.controls.test_inbox_on ? "On" : "Off"}</span><i></i></button></header>
        <div class="field pv-in"><label for="st-tia">Address of your test inbox</label><input id="st-tia" class="input" type="email" autocomplete="off" value="${esc(cur.controls.test_inbox)}" placeholder="name@yourcompany.com"></div></section>`}
      <section class="st-card"><header>${pic("question")}<div><h2>Limits</h2><p>Checked every time, before anything is sent or decided.</p></div></header><div class="st-nums">${stStep("mpp", "Emails to one person", "After this many, nothing more goes to them", cur.controls.max_per_person, 1, 20, 1, "emails")}${stStep("abl", "Ask me when it is less sure than", "How certain it must be about what a reply means", cur.controls.ask_below, 50, 100, 5, "percent")}</div></section>
      <section class="st-card"><header>${pic("person")}<div><h2>Sign-in</h2><p>${s.sign_in ? "Only people with the password can open Sprinto." : s.hosted ? "Anyone with the link can open this. Add SPRINTO_PASSWORD in your Vercel settings to close it." : "Not needed on your own computer. On the live site, add SPRINTO_PASSWORD in Vercel to close it."}</p></div>${s.sign_in ? '<button type="button" class="btn k3" id="st-out">Sign out</button>' : ""}</header></section>
      ${t ? `<section class="st-card"><header><div><h2>How often you send it unchanged</h2><p>The line marks the goal: ${pct(t.target_accept)} unchanged, at most ${pct(t.max_reject)} rejected.</p></div></header>
        <ul class="st-tr">${t.kinds.map((k) => { const ready = k.reviewed >= MIN, ok = ready && k.accept_rate >= t.target_accept && k.reject_rate <= t.max_reject;
          return `<li>${pic({ initial: "mail", follow_up: "mailclock", reply: "reply" }[k.kind] || "mail")}<div class="st-tl"><b>${esc(k.label)}</b><small>${k.reviewed ? `${k.unedited} of ${k.reviewed} unchanged, ${k.rejected} rejected` : "None reviewed yet"}</small></div>
            <span class="st-tube" role="img" aria-label="${k.accept_rate == null ? "No reviews yet" : `${pct(k.accept_rate)} unchanged, goal ${pct(t.target_accept)}`}"><i class="${ok ? "ok" : ""}" style="width:${Math.round((k.accept_rate || 0) * 100)}%"></i><em style="left:${t.target_accept * 100}%"></em></span>
            <strong>${k.accept_rate == null ? "" : pct(k.accept_rate)}</strong><p class="${ready ? (ok ? "good" : "warn") : ""}">${ready ? (ok ? "Goal reached. A quick read is enough" : "Keep reading these closely") : `${plural(MIN - k.reviewed, "more review")} before this says much`}</p></li>`; }).join("")}</ul>
        <a class="btn k3" href="#/learning">See what it learned from your edits${icon("arrow")}</a></section>` : ""}`;
    $("#st-pause", P).onclick = (e) => withBusy(e.currentTarget, async () => { await setPaused(!state.meta?.paused); $(".pv-ban", main)?.remove(); $(".page", main).insertAdjacentHTML("afterbegin", agentBanner()); draw(); });
    if (!state.meta?.sends_to) $("#st-ti", P).onclick = (e) => { const c = cur.controls; c.test_inbox_on = !c.test_inbox_on; e.currentTarget.setAttribute("aria-checked", c.test_inbox_on); e.currentTarget.firstElementChild.textContent = c.test_inbox_on ? "On" : "Off"; if (c.test_inbox_on && !c.test_inbox) $("#st-tia", P).focus(); refresh(); };
    if (!state.meta?.sends_to) $("#st-tia", P).oninput = (e) => { cur.controls.test_inbox = e.target.value.trim(); refresh(); };
    wire({ mpp: ["controls", "max_per_person"], abl: ["controls", "ask_below"] }, () => {});
    if ($("#st-out", P)) $("#st-out", P).onclick = (e) => withBusy(e.currentTarget, async () => { await api("POST", "/api/sign-out"); location.href = "/login"; });
  };

  const draw = () => { ({ fit, emails, calls, approvals })[tab](); P.setAttribute("aria-labelledby", `st-t-${tab}`); refresh(); };
  const go = (k, focus) => { tab = k; history.replaceState(null, "", `#/settings${k === "fit" ? "" : `?tab=${k}`}`); state.at = location.hash; draw(); if (focus) $(`#st-t-${k}`, main).focus({ preventScroll: true }); };
  $$(".st-tab", main).forEach((b, i, all) => { b.onclick = () => go(b.dataset.tab); b.onkeydown = (e) => { const by = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]; if (by) { e.preventDefault(); go(all[(i + by + all.length) % all.length].dataset.tab, true); } }; });
  draw();
  state.live = null;
}
