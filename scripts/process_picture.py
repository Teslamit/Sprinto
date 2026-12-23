"""Draw the process for the README, in light and dark: python scripts/process_picture.py"""
import sys
import textwrap
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.story import LEARN, STAGES  # noqa: E402

THEMES = {
    "light": dict(panel="#eaf0fb", card="#ffffff", ink="#14213f", soft="#42527a", line="#c3d1ec", blue="#2457d6", on="#ffffff", arrow="#5b77b5", you="#fff1cf", youline="#d9982a", youink="#6b4700", yousoft="#7a5716", learn="#ddf3ea", learnline="#3f9d78", learnink="#0d523c"),
    "dark": dict(panel="#14213b", card="#1d2f55", ink="#eef3ff", soft="#bccae8", line="#3a5186", blue="#3d73ee", on="#ffffff", arrow="#8fabe6", you="#4a3714", youline="#e3a93f", youink="#ffe3a6", yousoft="#f0d49a", learn="#143d38", learnline="#4fb893", learnink="#b5f0d8"),
}
W, X0, CW, GAP, CH, TOP = 1000, 212, 232, 32, 112, 20


def draw(c: dict) -> str:
    out, y, n = [], 0, 0
    text = lambda x, y, s, size, fill, weight=400, anchor="start": f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(s)}</text>'
    for i, (stage, steps) in enumerate(STAGES):
        h = TOP * 2 + CH + (74 if i == 1 else 0)
        out.append(f'<rect x="1" y="{y + 1}" width="{W - 2}" height="{h}" rx="18" fill="{c["panel"]}"/>')
        mid = y + TOP + CH / 2
        for k, part in enumerate(textwrap.wrap(stage, 14)):
            out.append(text(28, mid - 6 + k * 26, part, 21, c["ink"], 700))
        for k, (name, what, who) in enumerate(steps):
            n += 1
            x, t, you = X0 + k * (CW + GAP), y + TOP, who == "you"
            out.append(f'<rect x="{x}" y="{t}" width="{CW}" height="{CH}" rx="14" fill="{c["you"] if you else c["card"]}" stroke="{c["youline"] if you else c["line"]}" stroke-width="{2.5 if you else 1.5}"/>')
            out.append(f'<circle cx="{x + 28}" cy="{t + 31}" r="14" fill="{c["youline"] if you else c["blue"]}"/>' + text(x + 28, t + 36.5, str(n), 15, "#2b1c00" if you else c["on"], 700, "middle"))
            out.append(text(x + 51, t + 38, name, 20, c["youink"] if you else c["ink"], 700))
            for j, line in enumerate(textwrap.wrap(what, 25)):
                out.append(text(x + 16, t + 70 + j * 22, line, 16.5, c["yousoft"] if you else c["soft"]))
            if k:
                out.append(f'<path d="M{x - GAP + 5} {t + CH / 2}H{x - 7}" stroke="{c["arrow"]}" stroke-width="2.5" marker-end="url(#a)"/>')
        if i == 1:  # what you change comes back into the writing
            ly, wx, ax = y + TOP + CH + 28, X0 + CW + GAP, X0 + 2 * (CW + GAP)
            out.append(f'<rect x="{X0}" y="{ly}" width="{3 * CW + 2 * GAP}" height="46" rx="12" fill="{c["learn"]}" stroke="{c["learnline"]}" stroke-width="1.5"/>')
            out.append(f'<text x="{X0 + 18}" y="{ly + 29}" font-size="17" fill="{c["learnink"]}"><tspan font-weight="700">{LEARN[0]}</tspan><tspan dx="10">{LEARN[1]}</tspan></text>')
            out.append(f'<path d="M{ax + CW / 2} {ly - 26}V{ly - 6}" stroke="{c["learnline"]}" stroke-width="2.5" marker-end="url(#l)"/>')
            out.append(f'<path d="M{wx + CW / 2} {ly - 2}V{ly - 22}" stroke="{c["learnline"]}" stroke-width="2.5" marker-end="url(#l)"/>')
        y += h
        if i < len(STAGES) - 1:
            out.append(f'<path d="M98 {y + 4}V{y + 21}" stroke="{c["arrow"]}" stroke-width="2.5" marker-end="url(#a)"/>')
            y += 30
    key = y + 36
    out.append(f'<circle cx="34" cy="{key - 5}" r="8" fill="{c["blue"]}"/>' + text(50, key, "The agent does this", 16.5, c["soft"]))
    out.append(f'<circle cx="238" cy="{key - 5}" r="8" fill="{c["youline"]}"/>' + text(254, key, "You decide", 16.5, c["soft"]))
    out.append(f'<circle cx="378" cy="{key - 5}" r="8" fill="{c["learnline"]}"/>' + text(394, key, "Your edits teach it", 16.5, c["soft"]))
    H = key + 14
    tip = lambda i, col: f'<marker id="{i}" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto"><path d="M0 0L10 5L0 10z" fill="{col}"/></marker>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:g}" width="{W}" height="{H:g}" role="img" font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',\'Noto Sans\',Helvetica,Arial,sans-serif">'
            f'<title>How Sprinto works, in 12 steps</title><defs>{tip("a", c["arrow"])}{tip("l", c["learnline"])}</defs>' + "".join(out) + "</svg>\n")


for theme, colours in THEMES.items():
    (ROOT / "docs" / f"process-{theme}.svg").write_text(draw(colours), encoding="utf-8")
