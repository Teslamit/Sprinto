/* The tile that stands for a piece of work: a Microsoft Fluent colour icon (static/icons, MIT licence) on a white tile, the
   same tile the connected services use. When a real service did the work, its own logo is shown instead. A small badge says
   how it went. Buttons and the menu use the simple Phosphor set in icons.js. */
"use strict";

// every name the app uses for a piece of work, and the picture that stands for it
const ART = { mail: "mail", mailcheck: "mail", mailalert: "mailalert", mailclock: "mailclock", user: "person", person: "person", people: "people", available: "available", globe: "globe", radar: "fit", target: "fit",
  calendar: "calendarok", play: "agents", robot: "agents", check: "doc", file: "doc", doc: "doc", edit: "pen", pen: "pen", store: "db", db: "db", tool: "search", search: "search", info: "search", arrow: "move", move: "move",
  shield: "shield", memory: "rules", bulb: "rules", refresh: "refresh", alert: "alert", stop: "stop", x: "stop", plus: "company", company: "company", inbox: "drafts", reply: "drafts", tick: "tick", upload: "upload",
  clock: "clock", news: "news", send: "send", text: "text", question: "question", settings: "settings", activity: "history" };
const ART_BADGE = { good: ["#178a5b", '<path d="m4.5 8.2 2.3 2.3 4.6-4.9"/>'], bad: ["#c8344a", '<path d="m5.3 5.3 5.4 5.4M10.7 5.3l-5.4 5.4"/>'], you: ["#b96a00", '<path d="M8 4.5v4M8 11.4h.01"/>'], warn: ["#b96a00", '<path d="M8 4.5v4M8 11.4h.01"/>'] };
const BRANDS = { hunter: "hunter.png", gmail: "email.svg", gcal: "calendar.svg", hubspot: "crm.svg", techcrunch: "techcrunch.svg", google_news: "news.svg", dealroom: "dealroom.png" };
const art = (name) => `<img class="pic-a" src="/static/icons/${ART[name] || "search"}.svg?v=1" alt="" draggable="false">`;
function pic(name, tone = "", { spin = false, brand = "", size = "" } = {}) {
  const loud = ["alert", "stop", "refresh"].includes(ART[name]), b = loud ? null : ART_BADGE[tone];
  return `<span class="pic${size ? ` ${size}` : ""}${spin ? " spin" : ""}" aria-hidden="true">${BRANDS[brand] ? `<img class="pic-a" src="/static/logos/${BRANDS[brand]}?v=2" alt="">` : art(name)}${b ? `<svg class="pic-b" viewBox="0 0 16 16" style="--q:${b[0]}">${b[1]}</svg>` : ""}</span>`;
}
