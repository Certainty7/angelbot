#!/usr/bin/env bash
# Lighthouse evidence for the release gate. Runs against `astro preview`, which serves the exact
# dist/ that Cloudflare Pages publishes. Not part of the build and not a deploy dependency.
#
#   bash website/scripts/lighthouse.sh [port]
#
# Reports land in website/qa/lighthouse/ as JSON (the machine record) and HTML (the readable one).
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PORT="${1:-4321}"
OUT="$ROOT/website/qa/lighthouse"
LH_VERSION="13.6.0"
CHROME_PATH="${CHROME_PATH:-$(find "$HOME/.cache/ms-playwright" "${PLAYWRIGHT_BROWSERS_PATH:-/nonexistent}" \
  -maxdepth 3 -type f -name chrome 2>/dev/null | head -1 || true)}"

[ -d "$ROOT/website/dist" ] || { echo "build first: bash website/scripts/build.sh" >&2; exit 1; }
[ -n "$CHROME_PATH" ] || { echo "no chromium found; run npx playwright install chromium" >&2; exit 1; }

mkdir -p "$OUT"
# Old reports would mix into the summary below, so each run starts clean.
rm -f "$OUT"/*.report.json "$OUT"/*.report.html
export CHROME_PATH

# Mobile is Lighthouse's default (Moto G Power, slow 4G, 4x CPU); desktop uses its preset.
for page in "home:/" "ar:/ar/" "commands:/commands/" "ar-commands:/ar/commands/"; do
  name="${page%%:*}"
  path="${page#*:}"
  for form in mobile desktop; do
    preset=()
    [ "$form" = desktop ] && preset=(--preset=desktop)
    echo "[lighthouse] $path ($form) -> $OUT/$name-$form"
    npx --yes "lighthouse@$LH_VERSION" "http://127.0.0.1:$PORT$path" --quiet ${preset[@]+"${preset[@]}"} \
      --chrome-flags='--headless=new --no-sandbox --disable-dev-shm-usage' \
      --output=json --output=html --output-path="$OUT/$name-$form" >/dev/null
  done
done

python3 - "$OUT" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
for path in sorted(out.glob('*.report.json')):
    data = json.loads(path.read_text())
    scores = {k: round(v['score'] * 100) for k, v in data['categories'].items() if v.get('score') is not None}
    audits = data.get('audits', {})
    def metric(audit, fmt, scale=1):
        value = audits.get(audit, {}).get('numericValue')
        return 'n/a' if value is None else format(value / scale, fmt)
    lcp = metric('largest-contentful-paint', '.2f', 1000)
    cls = metric('cumulative-layout-shift', '.3f')
    tbt = metric('total-blocking-time', '.0f')
    print(f"{path.stem.replace('.report', ''):<22} {scores}  LCP {lcp}s  CLS {cls}  TBT {tbt}ms")
PY
