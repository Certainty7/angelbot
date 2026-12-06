#!/usr/bin/env python3
"""Render the Arabic recall probe as a Rose Night RTL table (`docs/screenshots/recall-probe.svg`).

Usage:
    python3 tools/design/gen_recall_svg.py --in /tmp/recall.txt --out docs/screenshots/recall-probe.svg
"""

from __future__ import annotations

import argparse
import pathlib
import re

W = 980
PAD = 36
HEAD_H = 110
TH_H = 38
ROW_H = 44

AR = "'Cairo', 'Noto Kufi Arabic', system-ui, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, monospace"

# Rose Night palette
BG = "#14100F"
HEADER_BG = "#1C1617"
ROW_EVEN = "#241C1E"
ROW_ODD = "#1E1719"
PILL = "#2A2023"
TINT = "#33262A"
ACCENT = "#E9A9B6"
ACCENT_SOFT = "#F3CFD6"
INK = "#F6EEEC"
SECONDARY = "#DCCCCA"
MUTED = "#B7A2A1"
PASS_GREEN = "#7ED3A6"
FAIL_CORAL = "#E87C88"
BORDER = "#4A383C"

LINE = re.compile(r"^\[(HIT|MISS)\s*\]\s+(\S+)\s+'(.*?)'\s+q='(.*?)'\s+n=(\d+)")


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def parse(text: str) -> list[tuple[str, str, str, str, str]]:
    rows = []
    for line in text.splitlines():
        match = LINE.match(line.strip())
        if match:
            rows.append(match.groups())
    return rows


def brand_mark(x: float, y: float, size: float = 44.0) -> str:
    scale = size / 96.0
    return (
        f'  <g transform="translate({x} {y})">\n'
        f'    <rect width="{size}" height="{size}" rx="11" fill="{PILL}" stroke="{BORDER}"/>\n'
        f'    <g transform="scale({scale:.4f})">\n'
        f'      <path d="M 45.20 8.00 L 48.00 8.00 L 33.00 88.00 L 8.00 88.00 Z" fill="{INK}"/>\n'
        f'      <path d="M 50.80 8.00 L 48.00 8.00 L 63.00 88.00 L 88.00 88.00 Z" fill="{INK}"/>\n'
        f'      <circle cx="48" cy="50.00" r="6.00" fill="{ACCENT}"/>\n'
        f'    </g>\n'
        f'  </g>'
    )


def render(rows: list[tuple[str, str, str, str, str]]) -> str:
    table_y = HEAD_H
    body_start = table_y + TH_H
    footer_h = 56
    height = body_start + ROW_H * len(rows) + footer_h
    right = W - PAD

    # Right-to-left column anchors: Category -> Fact -> Question -> Rows
    cols = {"cat": right - 67, "fact": right - 180, "q": right - 470, "n": PAD + 20}
    body = []
    for i, (hit, cat, fact, question, n) in enumerate(rows):
        row_y = body_start + i * ROW_H
        cy = row_y + ROW_H / 2 + 5
        fill = ROW_EVEN if i % 2 == 0 else ROW_ODD
        mark = PASS_GREEN if hit == "HIT" else FAIL_CORAL
        body.append(
            f'    <rect x="{PAD}" y="{row_y}" width="{W - PAD * 2}" height="{ROW_H}" fill="{fill}"/>\n'
            f'    <rect x="{right - 118}" y="{row_y + 10}" width="102" height="24" rx="12" fill="{PILL}" stroke="{BORDER}"/>\n'
            f'    <text x="{cols["cat"]}" y="{cy - 1}" text-anchor="middle" direction="ltr" fill="{ACCENT}" '
            f'font-family="{MONO}" font-size="11.5" font-weight="600">{esc(cat)}</text>\n'
            f'    <circle cx="{right - 134}" cy="{row_y + ROW_H / 2}" r="4" fill="{mark}"/>\n'
            f'    <text x="{cols["fact"]}" y="{cy}" text-anchor="start" direction="rtl" fill="{INK}" '
            f'font-family="{AR}" font-size="15">{esc(fact)}</text>\n'
            f'    <text x="{cols["q"]}" y="{cy}" text-anchor="start" direction="rtl" fill="{SECONDARY}" '
            f'font-family="{AR}" font-size="14">{esc(question)}</text>\n'
            f'    <text x="{cols["n"]}" y="{cy}" text-anchor="start" direction="ltr" fill="{MUTED}" '
            f'font-family="{MONO}" font-size="12">n={esc(n)}</text>'
        )

    th_y = table_y + 24
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" role="img">
  <title>recall probe — 10/10</title>
  <desc>Ten stored facts are retrieved by a paraphrased question, on a temporary copy of the database.</desc>
  <rect width="{W}" height="{height}" rx="16" fill="{BG}" stroke="{BORDER}"/>
  <path d="M0 16a16 16 0 0 1 16-16h{W - 32}a16 16 0 0 1 16 16v{HEAD_H - 16}H0Z" fill="{HEADER_BG}"/>
  <path d="M0 {HEAD_H} H{W}" stroke="{BORDER}" stroke-width="1"/>
{brand_mark(PAD, 31, 44)}
  <text x="{PAD + 58}" y="51" text-anchor="start" direction="ltr" fill="{SECONDARY}" font-family="{MONO}" font-size="12.5" font-weight="600">angelbot · recall probe</text>
  <text x="{PAD + 58}" y="70" text-anchor="start" direction="ltr" fill="{PASS_GREEN}" font-family="{MONO}" font-size="12" font-weight="600">10/10 HIT · FTS5 + isolated copy</text>
  <text x="{right}" y="48" text-anchor="start" direction="rtl" fill="{INK}" font-family="{AR}" font-size="21" font-weight="700">فحص الاستدعاء: عشرة أسئلة مُعاد صياغتها</text>
  <text x="{right}" y="75" text-anchor="start" direction="rtl" fill="{MUTED}" font-family="{AR}" font-size="13">قاعدة SQLite مؤقتة ببيانات تجريبية، ودون أي اتصال خارجي</text>

  <rect x="{PAD}" y="{table_y + 6}" width="{W - PAD * 2}" height="{TH_H - 6}" rx="8" fill="{PILL}"/>
  <g font-size="12.5" fill="{ACCENT_SOFT}" font-family="{AR}" font-weight="700">
    <text x="{cols["cat"]}" y="{th_y + 3}" text-anchor="middle" direction="rtl">التصنيف</text>
    <text x="{cols["fact"]}" y="{th_y + 3}" text-anchor="start" direction="rtl">الحقيقة المخزّنة</text>
    <text x="{cols["q"]}" y="{th_y + 3}" text-anchor="start" direction="rtl">صياغة السؤال</text>
    <text x="{cols["n"]}" y="{th_y + 3}" text-anchor="start" direction="ltr" font-family="{MONO}">rows</text>
  </g>
  <g>
{chr(10).join(body)}
  </g>
  <text x="{right}" y="{height - 20}" text-anchor="start" direction="rtl" fill="{PASS_GREEN}" font-family="{AR}" font-size="14.5" font-weight="700">النتيجة 10/10 — استرجاع كل حقيقة مخزّنة من سؤال مُعاد صياغته</text>
</svg>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--in", dest="src", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    text = pathlib.Path(args.src).read_text(encoding="utf-8")
    rows = parse(text)
    if len(rows) != 10 or any(row[0] != "HIT" for row in rows):
        raise SystemExit(f"expected 10 HIT rows, parsed {len(rows)}: {[r[0] for r in rows]}")
    pathlib.Path(args.out).write_text(render(rows), encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
