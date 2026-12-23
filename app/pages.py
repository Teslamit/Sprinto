"""The pages people see outside the app: what Sprinto does, signing in, and choosing a time for a call. Plain HTML, no script needed."""
from __future__ import annotations

from datetime import datetime
from html import escape

from app import story
from app.agents import booking, scheduling

CHECK = '<svg viewBox="0 0 256 256" aria-hidden="true"><path fill="currentColor" d="M232.49,80.49l-128,128a12,12,0,0,1-17,0l-56-56a12,12,0,1,1,17-17L96,183,215.51,63.51a12,12,0,0,1,17,17Z"/></svg>'
CSS = """
:root{--bg:#eef3fc;--card:#ffffff;--ink:#14213f;--soft:#4b5c80;--line:#d5dff1;--blue:#2457d6;--blue2:#1b47b5;--ok:#0d6b4f;--okbg:#e2f5ed;--bad:#a12a2a;--badbg:#fdeaea}
@media (prefers-color-scheme:dark){:root{--bg:#0c1527;--card:#14213b;--ink:#eef3ff;--soft:#a9b8d8;--line:#2a3b61;--blue:#3d73ee;--blue2:#2b5fd9;--ok:#8ce0bf;--okbg:#123a35;--bad:#ffb4b4;--badbg:#3f1d2a}}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:var(--bg);color:var(--ink);font:16px/1.55 "IBM Plex Sans",system-ui,-apple-system,"Segoe UI",Arial,sans-serif;display:grid;place-items:center;padding:28px 16px}
main{width:min(620px,100%);background:var(--card);border:1px solid var(--line);border-radius:20px;padding:34px clamp(20px,5vw,40px);box-shadow:0 24px 60px -28px rgba(14,32,80,.45)}
.b{display:flex;align-items:center;gap:10px;font-weight:600;margin-bottom:26px}.b i{display:grid;place-items:center;width:32px;height:32px;border-radius:9px;background:var(--blue);color:#fff}.b svg{width:18px}
h1{font:600 26px/1.25 "Space Grotesk","IBM Plex Sans",system-ui,sans-serif;margin:0 0 8px}p{margin:0 0 18px;color:var(--soft)}
.when{display:flex;align-items:center;gap:14px;border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:20px 0}.when b{display:block;font-size:19px;color:var(--ink)}.when span{color:var(--soft)}
.ok{display:grid;place-items:center;flex:none;width:44px;height:44px;border-radius:50%;background:var(--okbg);color:var(--ok)}.ok svg{width:22px}
button,.a{font:600 16px/1 inherit;font-family:inherit;cursor:pointer;border-radius:11px;padding:15px 22px;border:1px solid transparent;text-decoration:none;display:inline-block}
.go{background:var(--blue);color:#fff;box-shadow:0 3px 0 var(--blue2)}.go:hover{filter:brightness(1.06)}.go:active{transform:translateY(2px);box-shadow:none}
.q{background:transparent;color:var(--ink);border-color:var(--line)}.q:hover{border-color:var(--blue)}
button:focus-visible,.a:focus-visible,input:focus-visible{outline:3px solid var(--blue);outline-offset:3px}
.row{display:flex;flex-wrap:wrap;gap:12px}h2{font:600 16px/1.4 inherit;font-family:inherit;margin:22px 0 10px}.t{display:flex;flex-wrap:wrap;gap:8px;margin:0}
.t button{padding:12px 15px;background:transparent;color:var(--ink);border-color:var(--line);font-variant-numeric:tabular-nums}.t button:hover{border-color:var(--blue);background:color-mix(in srgb,var(--blue) 12%,transparent)}
.n{border-radius:12px;padding:12px 15px;margin:0 0 18px;background:var(--badbg);color:var(--bad)}.n.i{background:var(--okbg);color:var(--ok)}
label{display:block;font-weight:600;margin:0 0 8px}input{width:100%;font:inherit;color:var(--ink);background:transparent;border:1px solid var(--line);border-radius:11px;padding:14px;margin:0 0 18px}
"""

# the front page: what Sprinto solves and how, beside the sign-in
STORY = """
:root{--panel:#e3ebfa;--you:#fff1cf;--youl:#d9982a;--youi:#6b4700;--lr:#ddf3ea;--lrl:#3f9d78;--lri:#0d523c}
@media (prefers-color-scheme:dark){:root{--panel:#111d36;--you:#4a3714;--youl:#e3a93f;--youi:#ffe3a6;--lr:#143d38;--lrl:#4fb893;--lri:#b5f0d8}}
body.f{display:block;padding:clamp(20px,4vw,48px) 16px 56px}.f main,.f .st{width:min(1120px,100%);margin:0 auto}
.f main{display:grid;grid-template-columns:1fr minmax(300px,400px);gap:28px 48px;align-items:center}
.f main .b{margin-bottom:20px}.f .big{font-size:clamp(28px,3.6vw,40px);line-height:1.15;margin:0 0 14px;text-wrap:balance}.f .hi p{font-size:18px;margin:0;max-width:56ch}
.f .in{background:var(--bg);border:1px solid var(--line);border-radius:16px;padding:24px}.f .in h1,.f .in h2{font:600 22px/1.25 "Space Grotesk","IBM Plex Sans",system-ui,sans-serif;margin:0 0 6px}.f .in form,.f .in p:last-child{margin-bottom:0}.f .in input{background:var(--card)}.f .in button,.f .in .a{font-size:17px;line-height:1.2;width:100%;text-align:center}
.st{padding-top:52px}.st>h2{font:600 26px/1.25 "Space Grotesk","IBM Plex Sans",system-ui,sans-serif;margin:0 0 6px}.st>p{max-width:92ch}.ps span,.sg span,.st>p{text-wrap:pretty}.sg li span{display:block;text-wrap:balance}
.ps{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:16px;margin:0;padding:0;list-style:none}
.ps li{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px}.ps b,.sg b{display:block;color:var(--ink);font-size:17px;line-height:1.35;margin-bottom:5px}.ps span,.sg span{color:var(--soft);font-size:15.5px;line-height:1.5}
.ps.s li{border-color:var(--blue);box-shadow:inset 0 4px 0 var(--blue)}
.sg{background:var(--panel);border-radius:18px;padding:18px;margin:0 0 14px;display:grid;grid-template-columns:150px 1fr;gap:14px 18px;align-items:center}.sg h3{font:600 19px/1.3 "Space Grotesk","IBM Plex Sans",system-ui,sans-serif;margin:0;padding-left:6px}
.sg ol{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(3,1fr);gap:30px}.sg li{position:relative;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
.sg li b{display:flex;align-items:center;gap:10px}.sg li i{flex:none;display:grid;place-items:center;width:28px;height:28px;border-radius:50%;background:var(--blue);color:#fff;font:600 14px/1 inherit;font-family:inherit;font-style:normal}
.sg li+li:before{content:"";position:absolute;left:-23px;top:50%;width:9px;height:9px;border:solid var(--soft);border-width:2px 2px 0 0;transform:translateY(-50%) rotate(45deg)}
.sg .y{background:var(--you);border:2px solid var(--youl)}.sg .y b,.sg .y span{color:var(--youi)}.sg .y i{background:var(--youl);color:#2b1c00}
.sg .l{grid-column:2;margin:0;background:var(--lr);border:1px solid var(--lrl);border-radius:12px;padding:11px 16px;color:var(--lri);font-size:15.5px}
@media (max-width:860px){.f main{grid-template-columns:1fr}.sg{grid-template-columns:1fr}.sg .l{grid-column:1}.sg h3{padding:0}}
@media (max-width:680px){.sg ol{grid-template-columns:1fr;gap:26px}.sg li+li:before{left:50%;top:-20px;transform:translateX(-50%) rotate(135deg)}}
"""


def _story() -> str:
    """The problem, the solution and the twelve steps. Nothing here comes from the workspace, so anybody may read it."""
    cards = lambda pairs: "".join(f"<li><b>{escape(a)}</b><span>{escape(b)}</span></li>" for a, b in pairs)
    n, stages = 0, ""
    for i, (stage, steps) in enumerate(story.STAGES):
        items = ""
        for name, what, who in steps:
            n += 1
            items += f'<li{" class=y" if who == "you" else ""}><b><i>{n}</i>{escape(name)}</b><span>{escape(what)}</span></li>'
        learn = f'<p class="l"><strong>{story.LEARN[0]}.</strong> {escape(story.LEARN[1])}.</p>' if i == 1 else ""
        stages += f'<div class="sg"><h3>{escape(stage)}</h3><ol start="{n - len(steps) + 1}">{items}</ol>{learn}</div>'
    return (f'<section class="st" id="problem"><h2>The problem</h2><p>Reaching companies at the moment they need a security certificate is hard to do by hand.</p><ul class="ps">{cards((p, w) for p, w, _, _ in story.PROBLEMS)}</ul></section>'
            f'<section class="st" id="solution"><h2>The solution proposed</h2><p>One agent does the research, the writing and the follow-through. Every decision to send stays with you.</p><ul class="ps s">{cards((a, h) for _, _, a, h in story.PROBLEMS)}</ul></section>'
            f'<section class="st" id="how"><h2>How it works</h2><p>Twelve steps in four stages. Blue steps are done by the agent. Yellow steps wait for you.</p>{stages}</section>')


def _front(title: str, box: str) -> str:
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><title>{escape(title)}</title><style>{CSS}{STORY}</style></head>'
            f'<body class="f"><main><div class="hi"><div class="b"><i>{CHECK}</i>Sprinto</div><h1 class="big">Find the right companies. Approve every email.</h1>'
            f'<p>Sprinto researches companies that need compliance, writes each email from facts, and books the call after you approve.</p></div><div class="in">{box}</div></main>{_story()}</body></html>')


def how() -> str:
    return _front("How Sprinto works", '<h2>See it with your companies</h2><p>Your companies, emails and calls are one click away.</p><a class="a go" href="/">Open Sprinto</a>')


def shell(title: str, inner: str) -> str:
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><title>{escape(title)}</title><style>{CSS}</style></head>'
            f'<body><main><div class="b"><i>{CHECK}</i>Sprinto</div>{inner}</main></body></html>')


def login(message: str = "") -> str:
    note = f'<p class="n" role="alert">{escape(message)}</p>' if message else ""
    return _front("Sign in to Sprinto Growth", f'<h2>Sign in</h2><p>This workspace is private. Enter its password to continue.</p>{note}'
                 '<form method="post" action="/login"><label for="p">Password</label><input id="p" name="password" type="password" autocomplete="current-password" required autofocus>'
                 '<button class="go">Sign in</button></form>')


def _when(start: datetime) -> tuple[str, str]:
    local = start.astimezone(scheduling.IST)
    return local.strftime("%A %d %B"), f"{local.strftime('%H:%M')} to {(local + scheduling.DURATION).strftime('%H:%M')} IST, 30 minutes"


def _slot(t: dict) -> str:
    return datetime.fromisoformat(t["start"]).strftime("%Y%m%dT%H%MZ")


def _days(days: list[dict], action: str) -> str:
    out = []
    for d in days:
        name = datetime.fromisoformat(d["day"]).strftime("%A %d %B")
        out.append(f'<h2>{name}</h2><form class="t" method="post" action="{action}">'
                   + "".join(f'<button name="t" value="{_slot(t)}" aria-label="{name}, {t["time"]} IST">{t["time"]}</button>' for t in d["times"]) + "</form>")
    return "".join(out) or "<p>There is no free time in the next days. Reply to the email and we will find one.</p>"


def message(title: str, detail: str) -> str:
    return shell(title, f"<h1>{escape(title)}</h1><p>{escape(detail)}</p>")


def booked(token: str, ctx: dict, note: str = "") -> str:
    m = ctx["meeting"]
    day, hours = _when(datetime.fromisoformat(m["start_utc"]))
    invite = "A calendar invitation is on its way to your inbox." if m["invited_at"] else "Keep this page: you can move the call from here."
    join = f'<p><a class="a q" href="{escape(m["video_link"])}">Open the video call</a></p>' if m["video_link"] else ""
    top = f'<p class="n i" role="status">{escape(note)}</p>' if note else ""
    return shell("Your call is booked", f'{top}<h1>Your call is booked</h1><p>{invite}</p><div class="when"><span class="ok">{CHECK}</span><div><b>{day}</b><span>{hours}</span></div></div>'
                 f'{join}<div class="row"><a class="a q" href="/book/{token}?move=1">Move this call</a></div>')


def choose(token: str, ctx: dict, *, moving: bool = False, problem: str = "", near: list[dict] | None = None) -> str:
    company = ctx["company"]
    action = f"/book/{token}/move" if moving else f"/book/{token}"
    days = booking.times(company, exclude_meeting=ctx["meeting"]["id"] if moving else None)
    head = "Move your call" if moving else "Choose a time for a 30-minute call"
    note = f'<p class="n" role="alert">{escape(problem)}</p>' if problem else ""
    if not ctx["live"]:
        note += '<p class="n i">Preview. The times start working once the email has been approved and sent.</p>'
    close = ""
    if near:
        close = '<h2>Closest free times</h2>' + f'<form class="t" method="post" action="{action}">' + "".join(
            f'<button name="t" value="{_slot(t)}">{escape(t["label"])}</button>' for t in near) + "</form>"
    lead = "Press a time to move it. Times are in India Standard Time (IST)." if moving else "Press a time to book it. Times are in India Standard Time (IST)."
    return shell(head, f"{note}<h1>{head}</h1><p>{lead}</p>{close}{_days(days, action)}")


def confirm(token: str, ctx: dict, start: datetime) -> str:
    """Opened from a time in the email. The booking happens on the press, so a mail scanner opening the link books nothing."""
    day, hours = _when(start)
    note = "" if ctx["live"] else '<p class="n i">Preview. The button starts working once the email has been approved and sent.</p>'
    return shell("Confirm your call", f'{note}<h1>Shall we talk then?</h1><p>One press books it. You can still move it afterwards.</p><div class="when"><div><b>{day}</b><span>{hours}</span></div></div>'
                 f'<div class="row"><form method="post" action="/book/{token}"><button class="go" name="t" value="{start.strftime("%Y%m%dT%H%MZ")}">Book this time</button></form>'
                 f'<a class="a q" href="/book/{token}">See other times</a></div>')
