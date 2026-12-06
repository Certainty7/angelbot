#!/usr/bin/env python3
"""Render a captured CLI run in Angel's Rose Night terminal theme.

Usage:
    python3 tools/design/gen_terminal_svg.py --title "angelbot · deploy gate" \
        --in /tmp/gate.txt --out docs/screenshots/deploy-gate.svg
"""

from __future__ import annotations

import argparse
import pathlib
import re

W = 960
PAD = 28
HEAD = 54
LINE = 21
MAX_CHARS = 110

MONO = "ui-monospace, SFMono-Regular, 'JetBrains Mono', Menlo, monospace"

# Rose Night palette
BG = "#14100F"
BAR = "#1C1617"
PILL_BG = "#2A2023"
BORDER = "#4A383C"
INK = "#F6EEEC"
SECONDARY = "#DCCCCA"
MUTED = "#B7A2A1"
ACCENT = "#E9A9B6"
PASS_GREEN = "#7ED3A6"
FAIL_CORAL = "#E87C88"

_SUMMARY_RE = re.compile(r"\b(\d+/\d+\s+checks\s+passed)\b")
_REPO_ROOT = str(pathlib.Path(__file__).resolve().parents[2])


def _sanitize_line(line: str) -> str:
    """Normalize local workspace paths so generated docs cards stay host-agnostic."""
    cleaned = line.replace(_REPO_ROOT, "/opt/angelbot")
    return re.sub(r"/data/OpenBot/Agents/[^\s/]+/angelbot", "/opt/angelbot", cleaned)


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def brand_mark(x: float, y: float, size: float = 28.0) -> str:
    scale = size / 96.0
    return (
        f'  <g transform="translate({x} {y})">\n'
        f'    <rect width="{size}" height="{size}" rx="7" fill="{PILL_BG}" stroke="{BORDER}"/>\n'
        f'    <g transform="scale({scale:.4f})">\n'
        f'      <path d="M 45.20 8.00 L 48.00 8.00 L 33.00 88.00 L 8.00 88.00 Z" fill="{INK}"/>\n'
        f'      <path d="M 50.80 8.00 L 48.00 8.00 L 63.00 88.00 L 88.00 88.00 Z" fill="{INK}"/>\n'
        f'      <circle cx="48" cy="50.00" r="6.00" fill="{ACCENT}"/>\n'
        f'    </g>\n'
        f'  </g>'
    )


def _shown(lines: list[str], budget: int) -> list[str]:
    clean = [
        _sanitize_line(line) for line in lines
        if line.strip() and not line.strip().startswith("ffmpeg is missing")
        and not line.strip().startswith("WARNING: using imageio_ffmpeg")
    ]
    clean = [line if len(line) <= MAX_CHARS else line[: MAX_CHARS - 1] + "…" for line in clean]
    if len(clean) <= budget:
        return clean
    head = clean[:6]
    tail = clean[-(budget - 7):]
    return head + ["…"] + tail


def _colour(line: str) -> str:
    if "[FAIL]" in line:
        return FAIL_CORAL
    if "checks passed" in line:
        return PASS_GREEN
    if "[PASS]" in line:
        return ACCENT
    if line.lstrip().startswith("…"):
        return MUTED
    return SECONDARY


def render(title: str, lines: list[str], budget: int = 30) -> str:
    raw_lines = [line.rstrip("\n") for line in lines]
    summary_label = "offline gate"
    for line in reversed(raw_lines):
        m = _SUMMARY_RE.search(line)
        if m:
            summary_label = m.group(1)
            break

    shown = _shown(raw_lines, budget)
    height = HEAD + PAD * 2 + LINE * len(shown)
    rows = "\n".join(
        f'    <text x="{PAD}" y="{HEAD + PAD + LINE * i + 14}" fill="{_colour(line)}" '
        f'xml:space="preserve">{esc(line)}</text>'
        for i, line in enumerate(shown)
    )
    badge_w = max(136, len(summary_label) * 7 + 28)
    badge_x = W - PAD - badge_w
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" role="img">
  <title>{esc(title)}</title>
  <desc>Captured output of the deploy gate: every check passes before the service starts.</desc>
  <rect width="{W}" height="{height}" rx="16" fill="{BG}" stroke="{BORDER}"/>
  <path d="M0 16a16 16 0 0 1 16-16h{W - 32}a16 16 0 0 1 16 16v{HEAD - 16}H0Z" fill="{BAR}"/>
  <path d="M0 {HEAD} H{W}" stroke="{BORDER}" stroke-width="1"/>
  <circle cx="24" cy="27" r="5" fill="{FAIL_CORAL}"/>
  <circle cx="42" cy="27" r="5" fill="{ACCENT}"/>
  <circle cx="60" cy="27" r="5" fill="{PASS_GREEN}"/>
{brand_mark(82, 13, 28)}
  <text x="122" y="31" text-anchor="start" fill="{INK}" font-family="{MONO}" font-size="13" font-weight="600">{esc(title)}</text>
  <rect x="{badge_x}" y="14" width="{badge_w}" height="26" rx="13" fill="{PILL_BG}" stroke="{BORDER}"/>
  <text x="{badge_x + badge_w / 2}" y="31" text-anchor="middle" fill="{PASS_GREEN}" font-family="{MONO}" font-size="11.5" font-weight="600">{esc(summary_label)}</text>
  <g font-family="{MONO}" font-size="12.8">
{rows}
  </g>
</svg>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title", required=True)
    parser.add_argument("--in", dest="src", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    lines = pathlib.Path(args.src).read_text(encoding="utf-8").splitlines()
    pathlib.Path(args.out).write_text(render(args.title, lines), encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
