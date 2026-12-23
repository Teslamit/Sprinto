/* One way to drag, used by the Pipeline board and the Meetings week. Mouse and pen only: on touch screens and by
   keyboard the same moves live in a menu or a button. Letting go somewhere that is not allowed glides the card back. */
"use strict";

let dragNow = null;
// o.item     selector of what can be lifted
// o.start    (el) => data, or null when this one can't be moved
// o.over     (data, x, y) while moving
// o.drop     (data, x, y) => a DOMRect to settle into, or null to glide back
// o.end      (data) always runs, after the card is down
// o.scroll   () => elements that scroll when the pointer nears their edge
function makeDraggable(root, o) {
  root.addEventListener("dragstart", (e) => e.preventDefault()); // links and images have their own browser drag
  root.addEventListener("pointerdown", (e) => {
    if (e.button || e.pointerType === "touch" || dragNow) return;
    const el = e.target.closest(o.item);
    if (!el || !root.contains(el) || e.target.closest("[data-nodrag]")) return;
    const x0 = e.clientX, y0 = e.clientY; let live = null, x = x0, y = y0, raf = 0;
    const lift = () => {
      const data = o.start(el); if (!data) { stop(); return; }
      const r = el.getBoundingClientRect(), ghost = el.cloneNode(true);
      ghost.removeAttribute("id"); ghost.setAttribute("aria-hidden", "true"); ghost.classList.add("drag-ghost");
      Object.assign(ghost.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` });
      document.body.appendChild(ghost); el.classList.add("drag-source"); document.body.classList.add("is-dragging");
      dragNow = live = { data, ghost, r };
      const edge = () => { if (!live) return;
        for (const s of o.scroll?.() || []) { const b = s.getBoundingClientRect();
          if (x > b.left && x < b.right && y > b.top && y < b.bottom) {
            if (s.scrollWidth > s.clientWidth) s.scrollLeft += x < b.left + 60 ? -12 : x > b.right - 60 ? 12 : 0;
            if (s.scrollHeight > s.clientHeight) s.scrollTop += y < b.top + 50 ? -10 : y > b.bottom - 50 ? 10 : 0; } }
        raf = requestAnimationFrame(edge); };
      raf = requestAnimationFrame(edge);
    };
    const move = (ev) => {
      x = ev.clientX; y = ev.clientY;
      if (!live) { if (Math.hypot(x - x0, y - y0) < 5) return; lift(); if (!live) return; }
      ev.preventDefault();
      live.ghost.style.transform = `translate(${x - x0}px, ${y - y0}px) scale(1.02)`;
      o.over(live.data, x, y);
    };
    const settle = (g, from, to) => { // straight to its place, no bounce
      const done = () => g.remove(); if (reducedMotion() || !to) return done();
      const a = g.animate([{ transform: g.style.transform }, { transform: `translate(${to.left - from.left}px, ${to.top - from.top}px) scale(1)` }], { duration: 200, easing: "cubic-bezier(.23,1,.32,1)", fill: "forwards" });
      a.onfinish = done; setTimeout(done, 400);
    };
    const finish = (drop) => {
      const d = live; stop(); if (!d) return;
      addEventListener("click", swallow, { capture: true, once: true }); setTimeout(() => removeEventListener("click", swallow, true), 50);
      const to = drop ? o.drop(d.data, x, y) : null;
      settle(d.ghost, d.r, to || d.r);
      setTimeout(() => el.classList.remove("drag-source"), to || reducedMotion() ? 0 : 190);
      o.end?.(d.data);
    };
    const swallow = (ev) => { ev.preventDefault(); ev.stopPropagation(); };
    const up = () => finish(true), cancel = () => finish(false);
    const key = (ev) => { if (ev.key === "Escape" && live) { ev.preventDefault(); ev.stopPropagation(); finish(false); } };
    function stop() { live = null; dragNow = null; cancelAnimationFrame(raf); document.body.classList.remove("is-dragging");
      removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", cancel); removeEventListener("blur", cancel); removeEventListener("keydown", key, true); }
    addEventListener("pointermove", move, { passive: false }); addEventListener("pointerup", up); addEventListener("pointercancel", cancel); addEventListener("blur", cancel); addEventListener("keydown", key, true);
  });
}
