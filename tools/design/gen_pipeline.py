#!/usr/bin/env python3
"""Angel — message pipeline figure in Rose Night theme (`docs/screenshots/message-pipeline.svg`).

Regenerate with:

    python3 tools/design/gen_pipeline.py
"""

from __future__ import annotations

import pathlib

W, H = 1200, 416
Y = 172
XS = [1068, 834, 600, 366, 132]  # RTL: stage 1 is rightmost
R_OUT, R_IN = 42, 28

# Rose Night palette
BG = "#14100F"
HEADER_BG = "#1C1617"
CARD = "#241C1E"
CHIP = "#2A2023"
TINT = "#33262A"
ACCENT = "#E9A9B6"
ACCENT_SOFT = "#F3CFD6"
INK = "#F6EEEC"
SECONDARY = "#DCCCCA"
MUTED = "#B7A2A1"
BORDER = "#4A383C"

STAGES = [
    ("حدث من Discord", "on_message · interaction"),
    ("الموجّه اللغوي", "angel/nl_router.py"),
    ("الذاكرة والأرشيف", "angel/database.py"),
    ("قرار مقترح", "angel/brain.py"),
    ("تنفيذ بعد التأكيد", "cogs/*"),
]
GATE_X = (XS[3] + XS[4]) / 2


def esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def brand_mark(x: float, y: float, size: float = 42.0) -> str:
    scale = size / 96.0
    return (
        f'  <g transform="translate({x} {y})">\n'
        f'    <rect width="{size}" height="{size}" rx="10" fill="{CHIP}" stroke="{BORDER}"/>\n'
        f'    <g transform="scale({scale:.4f})">\n'
        f'      <path d="M 45.20 8.00 L 48.00 8.00 L 33.00 88.00 L 8.00 88.00 Z" fill="{INK}"/>\n'
        f'      <path d="M 50.80 8.00 L 48.00 8.00 L 63.00 88.00 L 88.00 88.00 Z" fill="{INK}"/>\n'
        f'      <circle cx="48" cy="50.00" r="6.00" fill="{ACCENT}"/>\n'
        f'    </g>\n'
        f'  </g>'
    )


def node(i: int, x: int) -> str:
    title, module = STAGES[i]
    return f"""      <g class="stage" transform="translate({x} {Y})">
        <circle class="stage__ring" r="{R_OUT}"/>
        <circle class="stage__disc" r="{R_IN}"/>
        <text class="stage__num" y="1" text-anchor="middle" dominant-baseline="middle">{i + 1}</text>
        <g transform="translate(0 {R_OUT + 18})">
          <rect class="stage__pill" x="-92" y="0" width="184" height="58" rx="10"/>
          <text class="stage__title" y="24" text-anchor="middle" direction="rtl">{esc(title)}</text>
          <text class="stage__module" y="45" text-anchor="middle" direction="ltr">{esc(module)}</text>
        </g>
      </g>"""


def connector(x_from: int, x_to: int) -> str:
    """Arrow pointing left (RTL flow direction)."""
    x1, x2 = x_from - R_OUT - 12, x_to + R_OUT + 12
    return (
        f'      <path class="link" d="M{x1} {Y} H{x2 + 14}"/>'
        f'\n      <path class="link__head" d="M{x2} {Y} l12 -6 v12 z"/>'
    )


def gate() -> str:
    return f"""      <g class="gate" transform="translate({GATE_X} {Y})">
        <circle cx="0" cy="0" r="24" fill="{TINT}" opacity="0.65"/>
        <path class="gate__mark" d="M0 -18 L16 0 L0 18 L-16 0 Z"/>
        <text class="gate__label" y="-34" text-anchor="middle" direction="rtl">بوابة التأكيد</text>
      </g>"""


def return_arc() -> str:
    """Dashed return path under the stage pills: no confirmation, nothing executes."""
    x_gate, x_prev = GATE_X, XS[3]
    y_lane = Y + 146
    y_turn = Y + R_OUT + 84
    return (
        f'      <path class="return" d="M{x_gate} {Y + 26} V{y_lane} H{x_prev} V{y_turn}"/>'
        f'\n      <path class="return__head" d="M{x_prev} {y_turn - 2} l-6 11 h12 z"/>'
        f'\n      <text class="return__label" x="{(x_gate + x_prev) / 2}" y="{y_lane + 20}" '
        f'text-anchor="middle" direction="rtl">بلا تأكيد: لا تنفيذ</text>'
    )


STYLE = f"""
  .pipeline {{
    --bg: {BG}; --surface-card: {CARD}; --surface-chip: {CHIP}; --border-hair: {BORDER};
    --accent: {ACCENT}; --accent-soft: {ACCENT_SOFT}; --text-primary: {INK}; --text-muted: {MUTED};
    --font-mono: ui-monospace, SFMono-Regular, Menlo, monospace;
    --font-ar-display: 'Cairo', 'Noto Kufi Arabic', system-ui, sans-serif;
    --font-ar-text: 'Cairo', 'Noto Kufi Arabic', system-ui, sans-serif;
  }}
  .pipeline .link {{ fill: none; stroke: var(--border-hair); stroke-width: 1.5; }}
  .pipeline .link__head {{ fill: var(--accent); }}
  .pipeline .stage__ring {{ fill: none; stroke: var(--accent); stroke-width: 1.2; opacity: 0.45; }}
  .pipeline .stage__disc {{ fill: var(--surface-card); stroke: var(--border-hair); stroke-width: 1.2; }}
  .pipeline .stage__pill {{ fill: var(--surface-chip); stroke: var(--border-hair); stroke-width: 1; }}
  .pipeline .stage__num {{
    font-family: var(--font-mono); font-size: 16px; font-weight: 700;
    fill: var(--accent);
  }}
  .pipeline .stage__title {{
    font-family: var(--font-ar-display); font-weight: 700; font-size: 15.5px;
    fill: var(--text-primary);
  }}
  .pipeline .stage__module {{
    font-family: var(--font-mono); font-size: 11px; fill: var(--accent);
    letter-spacing: .01em;
  }}
  .pipeline .gate__mark {{ fill: var(--surface-card); stroke: var(--accent); stroke-width: 1.6; }}
  .pipeline .gate__label {{
    font-family: var(--font-ar-text); font-size: 12.5px; font-weight: 700; fill: var(--accent-soft);
  }}
  .pipeline .return {{
    fill: none; stroke: var(--accent); stroke-width: 1.2;
    stroke-dasharray: 4 5; opacity: 0.7;
  }}
  .pipeline .return__head {{ fill: var(--accent); opacity: 0.85; }}
  .pipeline .return__label {{
    font-family: var(--font-ar-text); font-size: 12px; fill: var(--text-muted);
  }}
  .pipeline .pipeline__foot {{
    font-family: var(--font-ar-text); font-size: 12.5px; fill: var(--text-muted);
  }}
"""


def render() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" class="pipeline" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="pipeline-title pipeline-desc">
  <title id="pipeline-title">مسار الرسالة في أنجل</title>
  <desc id="pipeline-desc">خمس مراحل من اليمين إلى اليسار: حدث من ديسكورد، الموجّه اللغوي، الذاكرة والأرشيف،
  قرار مقترح، ثم بوابة التأكيد قبل التنفيذ. إن لم يُؤكَّد القرار لا يُنفَّذ شيء.</desc>
  <style>{STYLE}</style>
  <defs>
    <radialGradient id="pipeGlow" cx="25%" cy="10%" r="55%">
      <stop offset="0%" stop-color="{ACCENT}" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="{BG}" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <rect width="{W}" height="{H}" rx="18" fill="{BG}"/>
  <rect width="{W}" height="{H}" rx="18" fill="url(#pipeGlow)"/>
  <path d="M0 18a18 18 0 0 1 18-18h{W - 36}a18 18 0 0 1 18 18v68H0Z" fill="{HEADER_BG}"/>
  <path d="M0 86 H{W}" stroke="{BORDER}" stroke-width="1"/>
{brand_mark(36, 22, 42)}
  <text x="92" y="40" text-anchor="start" direction="ltr" fill="{SECONDARY}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="13" font-weight="600">angelbot · message pipeline</text>
  <text x="92" y="59" text-anchor="start" direction="ltr" fill="{MUTED}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">RTL flow · 60s typed confirmation · frozen target IDs</text>
  <text x="{W - 36}" y="48" text-anchor="start" direction="rtl" fill="{INK}" font-family="'Cairo', 'Noto Kufi Arabic', system-ui, sans-serif" font-size="22" font-weight="700">مسار معالجة الرسائل</text>

  <g class="pipeline__body">
{connector(XS[0], XS[1])}
{connector(XS[1], XS[2])}
{connector(XS[2], XS[3])}
      <path class="link" d="M{XS[3] - R_OUT - 12} {Y} H{GATE_X + 20}"/>
      <path class="link" d="M{GATE_X - 20} {Y} H{XS[4] + R_OUT + 24}"/>
      <path class="link__head" d="M{XS[4] + R_OUT + 12} {Y} l12 -6 v12 z"/>
{gate()}
{return_arc()}
{node(0, XS[0])}
{node(1, XS[1])}
{node(2, XS[2])}
{node(3, XS[3])}
{node(4, XS[4])}
  </g>

  <text class="pipeline__foot" x="{W - 36}" y="{H - 20}" text-anchor="start" direction="rtl">
    النموذج يقترح، والبوابة تُقرّر — ولا إجراء إشرافي غير قابل للتراجع يُنفَّذ بلا تأكيد صريح.
  </text>
</svg>
"""


def main() -> None:
    root = pathlib.Path(__file__).resolve().parents[2]
    out = root / "docs/screenshots/message-pipeline.svg"
    out.write_text(render(), encoding="utf-8")
    print(f"wrote {out.relative_to(root)}")


if __name__ == "__main__":
    main()
