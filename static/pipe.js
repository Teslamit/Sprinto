/* Agent activity: the line of stations as one pipe. What each agent hands to the next one travels along it: facts, then a
   company that fits, then a person, then an email that stops at you, then the answer, then a call. It goes behind each
   station and comes out as the next thing. In a narrow window the pipe runs on to the row below. */
"use strict";

const AV_PASS = [["doc", "Facts"], ["company", "Good fit"], ["person", "Contact"], ["mail", "Draft"], ["mail", "Approved"], ["reply", "Reply"], ["calendar", "Call"]];
let avOff = null;

function avFlow(box) {
  if (avOff) avOff();
  const lis = $$("#av-team li", box);
  if (!lis.length) return;
  const svg = $(".av-pipe", box), go = $(".av-go", box);
  let anims = [], seen = true, size = "";

  const clear = () => { anims.forEach(([a]) => a.cancel()); anims = []; };
  // every part keeps to the page clock, so a refresh of the numbers never makes the flow jump
  const run = () => anims.forEach(([a, at]) => { if (seen && !document.hidden) { a.play(); a.startTime = at; } else a.pause(); });

  const build = () => {
    const W = box.clientWidth, H = box.clientHeight;
    if (!W || size === `${W}x${H}`) return;
    size = `${W}x${H}`; clear();
    const o = box.getBoundingClientRect();
    const at = lis.map((li, i) => {
      const p = $(".pic", li).getBoundingClientRect(), l = li.getBoundingClientRect();
      return { x: p.left - o.left - box.clientLeft + p.width / 2, y: p.top - o.top - box.clientTop + p.height / 2, top: l.top - o.top, end: l.bottom - o.top, c: AV_TEAM[i][0] === "you" ? "var(--pipe-you)" : "var(--pipe)" };
    });
    const rowEnd = (a) => Math.max(...at.filter((s) => Math.abs(s.y - a.y) < 8).map((s) => s.end));
    const segs = at.slice(0, -1).map((a, i) => {
      const b = at[i + 1];
      if (Math.abs(a.y - b.y) < 8) return { flat: true, d: `M${a.x} ${a.y}H${b.x}`, ax: (a.x + b.x) / 2, ay: a.y };
      const m = (rowEnd(a) + b.top) / 2, R = W - 14, L = 14, q = 14;
      return { d: `M${a.x} ${a.y}H${R - q}Q${R} ${a.y} ${R} ${a.y + q}V${m - q}Q${R} ${m} ${R - q} ${m}H${L + q}Q${L} ${m} ${L} ${m + q}V${b.y - q}Q${L} ${b.y} ${L + q} ${b.y}H${b.x}`, ax: W / 2, ay: m };
    });

    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const grads = segs.map((s, i) => `<linearGradient id="avg${i}" gradientUnits="userSpaceOnUse" x1="${at[i].x}" y1="${at[i].y}" x2="${at[i + 1].x}" y2="${at[i + 1].y + 0.01}"><stop stop-color="${at[i].c}"/><stop offset="1" stop-color="${at[i + 1].c}"/></linearGradient>`).join("");
    const tubes = segs.map((s, i) => `<path class="e" d="${s.d}"/><path class="b" d="${s.d}" stroke="url(#avg${i})"/>${s.flat ? `<path class="h" d="${s.d}"/>` : ""}`).join("");
    const arrows = segs.map((s) => s.flat ? `<path class="a" d="M${s.ax - 2} ${s.ay - 4}l4 4-4 4"/>` : `<path class="a" d="M${s.ax + 2} ${s.ay - 4}l-4 4 4 4"/>`).join("");
    svg.innerHTML = `<defs>${grads}</defs>${tubes}${arrows}`;

    if (reducedMotion()) { go.innerHTML = ""; return; }
    go.innerHTML = AV_PASS.map(([k, say]) => `<span class="av-it"><span class="av-chip">${art(k)}${say}</span></span>`).join("");
    const tube = $$(".b", svg), took = segs.map((s) => s.flat ? 1500 : 3000), loop = Math.max(5600, ...took.map((d) => d + 900));
    let t = 0;
    segs.forEach((s, i) => {
      const len = tube[i].getTotalLength(), n = s.flat ? 12 : 60, d = took[i] / loop, kf = [], half = go.children[i].firstChild.offsetWidth / 2 + 4;  // the tag stays inside the card on the bends
      for (let j = 0; j <= n; j++) {
        const u = j / n, eased = u < 0.5 ? 2 * u * u : 1 - 2 * (1 - u) * (1 - u), pt = tube[i].getPointAtLength(len * (s.flat ? eased : u));
        kf.push({ offset: u * d, opacity: Math.min(1, u * 8, (1 - u) * 8), transform: `translate(${Math.max(half, Math.min(W - half, pt.x)).toFixed(1)}px, ${pt.y.toFixed(1)}px)` });
      }
      const stop = kf[n].transform;
      kf.push({ offset: d, opacity: 0, transform: stop }, { offset: 1, opacity: 0, transform: stop });
      anims.push([go.children[i].animate(kf, { duration: loop, iterations: Infinity }), t]);
      // the station gives a small nod when something arrives
      const hit = t + took[i];
      anims.push([$(".pic", lis[i + 1]).animate([{ transform: "scale(1)" }, { transform: "scale(1.1)", offset: 130 / loop }, { transform: "scale(1)", offset: 420 / loop }, { transform: "scale(1)" }], { duration: loop, iterations: Infinity }), hit - 90]);
      t = hit + (i === 3 ? 1500 : 350);  // the email waits at your station
    });
    run();
  };

  const ro = new ResizeObserver(build);
  const io = new IntersectionObserver((en) => { if (!box.isConnected) { if (avOff) avOff(); return; } seen = en[en.length - 1].isIntersecting; run(); });
  avOff = () => { clear(); ro.disconnect(); io.disconnect(); document.removeEventListener("visibilitychange", run); avOff = null; };
  ro.observe(box); io.observe(box); document.addEventListener("visibilitychange", run);
  build();
}
