#!/usr/bin/env python3
"""Angel — architecture diagram in Rose Night theme, generated from the repository lanes.

`LANES` is verified by `tests/test_docs_assets.py` so every `.py` / `cogs/*` path resolves on disk.
Regenerate after module layout updates:

    python3 tools/design/gen_architecture.py
"""

from __future__ import annotations

import pathlib

W = 1200
PAD = 40
HEAD = 124
LANE_H = 104
LANE_GAP = 18

AR = "'Cairo', 'Noto Kufi Arabic', system-ui, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, monospace"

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

LANES: list[tuple[str, str, list[tuple[str, str]]]] = [
    (
        "الوارد",
        "INBOUND",
        [("نقطة التشغيل", "bot.py"), ("أوامر السلاش", "cogs/*"), ("تفويض الصلاحيات", "angel/authz.py")],
    ),
    (
        "القرار",
        "DECISION",
        [("الموجّه اللغوي", "angel/nl_router.py"), ("الطابور", "angel/work_queue.py"), ("سلسلة النماذج", "angel/brain.py")],
    ),
    (
        "الحالة",
        "STATE",
        [("الذاكرة والأرشيف", "angel/database.py"), ("خط الوسائط", "angel/media.py"), ("الشبكة الآمنة", "angel/net.py")],
    ),
    (
        "الخارج",
        "OUTBOUND",
        [("بوابة التأكيد", "angel/confirmations.py"), ("واجهة ديسكورد", "discord.py")],
    ),
]

CHIP_W = 248
CHIP_H = 64
CHIP_GAP = 16
CHIPS_RIGHT = 942


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def brand_mark(x: float, y: float, size: float = 48.0) -> str:
    scale = size / 96.0
    return (
        f'  <g transform="translate({x} {y})">\n'
        f'    <rect width="{size}" height="{size}" rx="12" fill="{CHIP}" stroke="{BORDER}"/>\n'
        f'    <g transform="scale({scale:.4f})">\n'
        f'      <path d="M 45.20 8.00 L 48.00 8.00 L 33.00 88.00 L 8.00 88.00 Z" fill="{INK}"/>\n'
        f'      <path d="M 50.80 8.00 L 48.00 8.00 L 63.00 88.00 L 88.00 88.00 Z" fill="{INK}"/>\n'
        f'      <circle cx="48" cy="50.00" r="6.00" fill="{ACCENT}"/>\n'
        f'    </g>\n'
        f'  </g>'
    )


def lane(index: int, title: str, subtitle: str, chips: list[tuple[str, str]]) -> str:
    y = HEAD + index * (LANE_H + LANE_GAP)
    right_edge = W - PAD
    parts = [
        f'  <rect x="{PAD}" y="{y}" width="{W - PAD * 2}" height="{LANE_H}" rx="14" fill="{CARD}" stroke="{BORDER}"/>',
        f'  <rect x="{right_edge - 6}" y="{y + 16}" width="4" height="{LANE_H - 32}" rx="2" fill="{ACCENT}" opacity="0.85"/>',
        f'  <text x="{right_edge - 26}" y="{y + 44}" text-anchor="start" direction="rtl" fill="{INK}" '
        f'font-family="{AR}" font-size="20" font-weight="700">{esc(title)}</text>',
        f'  <text x="{right_edge - 26}" y="{y + 68}" text-anchor="end" direction="ltr" fill="{MUTED}" '
        f'font-family="{MONO}" font-size="11" letter-spacing="0.08em">{esc(subtitle)}</text>',
    ]
    for i, (label, module) in enumerate(chips):
        x = CHIPS_RIGHT - (i + 1) * CHIP_W - i * CHIP_GAP
        cy = y + LANE_H / 2
        parts += [
            f'  <rect x="{x}" y="{cy - CHIP_H / 2}" width="{CHIP_W}" height="{CHIP_H}" rx="10" fill="{CHIP}" stroke="{BORDER}"/>',
            f'  <text x="{x + CHIP_W / 2}" y="{cy - 7}" text-anchor="middle" direction="rtl" fill="{INK}" '
            f'font-family="{AR}" font-size="14" font-weight="600">{esc(label)}</text>',
            f'  <text x="{x + CHIP_W / 2}" y="{cy + 16}" text-anchor="middle" direction="ltr" fill="{ACCENT}" '
            f'font-family="{MONO}" font-size="12">{esc(module)}</text>',
        ]
    return "\n".join(parts)


def arrows() -> str:
    x = PAD + 62
    out = []
    for index in range(len(LANES) - 1):
        y1 = HEAD + index * (LANE_H + LANE_GAP) + LANE_H
        out.append(
            f'  <circle cx="{x}" cy="{y1 + LANE_GAP / 2}" r="9" fill="{TINT}" stroke="{BORDER}"/>'
            f'\n  <path d="M{x - 3.5} {y1 + LANE_GAP / 2 - 2} l3.5 5 l3.5 -5" fill="none" stroke="{ACCENT}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    return "\n".join(out)


def render() -> str:
    height = HEAD + len(LANES) * (LANE_H + LANE_GAP) + 34
    lanes = "\n".join(lane(i, title, sub, chips) for i, (title, sub, chips) in enumerate(LANES))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" role="img">
  <title>بنية أنجل</title>
  <desc>أربع طبقات من اليمين إلى اليسار: الوارد، ثم القرار، ثم الحالة، ثم الخارج. كل وحدة مكتوبة باسم ملفها.</desc>
  <defs>
    <radialGradient id="roseGlow" cx="88%" cy="8%" r="55%">
      <stop offset="0%" stop-color="{ACCENT}" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="{BG}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect width="{W}" height="{height}" rx="18" fill="{BG}" stroke="{BORDER}"/>
  <rect width="{W}" height="{height}" rx="18" fill="url(#roseGlow)"/>
  <path d="M0 18a18 18 0 0 1 18-18h{W - 36}a18 18 0 0 1 18 18v84H0Z" fill="{HEADER_BG}"/>
  <path d="M0 102 H{W}" stroke="{BORDER}" stroke-width="1"/>
{brand_mark(PAD, 27, 48)}
  <text x="{PAD + 64}" y="48" text-anchor="start" direction="ltr" fill="{SECONDARY}" font-family="{MONO}" font-size="13" font-weight="600">angelbot · architecture</text>
  <text x="{PAD + 64}" y="68" text-anchor="start" direction="ltr" fill="{MUTED}" font-family="{MONO}" font-size="11.5">single process · WAL SQLite · typed confirmation gate</text>
  <text x="{W - PAD}" y="49" text-anchor="start" direction="rtl" fill="{INK}" font-family="{AR}" font-size="28" font-weight="700">بنية أنجل</text>
  <text x="{W - PAD}" y="76" text-anchor="start" direction="rtl" fill="{MUTED}" font-family="{AR}" font-size="13.5">عملية واحدة وقاعدة SQLite واحدة، دون وسيط طوابير خارجي</text>
{lanes}
{arrows()}
</svg>
"""


def main() -> None:
    out = pathlib.Path(__file__).resolve().parents[2] / "docs/screenshots/architecture.svg"
    out.write_text(render(), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
