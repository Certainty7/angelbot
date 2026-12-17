# Angel website

Static bilingual Astro 7 + Preact + Tailwind 4 site: `/` (EN), `/ar/` (AR), `/en/*` 301 → `/`.

## Commands

```bash
cd website
npm ci
npm run dev         # local dev server
npm run build       # astro build + CSP hashes into dist/_headers
npm run typecheck   # astro check
npm run brand       # re-render favicons and OG images from src/assets/brand/
npm run test:e2e    # Playwright (Chromium, serves dist/ itself)
```

Deploy entry point (Cloudflare Pages, run from repo root) and Lighthouse reports:

```bash
bash website/scripts/build.sh
bash website/scripts/lighthouse.sh
```

`build.sh` (Cloudflare Pages command, run from repo root) runs the data generator, `npm ci`,
the build and publish-output guards. CI runs the same script; do not add a second build path.
E2E tests live in `tests/website/`; `test:e2e` sets `NODE_PATH` to this package's `node_modules`.

## Routes

| Path | Page |
|---|---|
| `/`, `/commands/`, … | English, `dir="ltr"` |
| `/ar/`, `/ar/commands/`, … | Arabic, `dir="rtl"` |
| `/en/…` | 301 to the same page at the root (`public/_redirects`) |

Pages link their pair with `hreflang` (`x-default` = English); 404 pages omit `hreflang`.
Theme boot (`theme-init.inline.js`) applies the stored theme before first paint; dark unless
`localStorage['angel-theme']` is `light`.

## Structure

```
website/
  src/pages/            EN routes at root, AR under pages/ar/
  src/layouts/Base.astro  head, hreflang, theme boot, header, footer
  src/components/       .astro markup; .tsx only for HeroDemo island
  src/i18n/             ui.ts, home.ts, content.ts, permission-notes.ts
  src/data/             commands.json, invite.json, changelog.json, site.json (generated)
  src/styles/global.css tokens, base, components, motion
  src/scripts/          site.ts, home-motion.ts, commands.ts, theme-init.inline.js
  src/assets/brand/     mark, favicon, OG sources (see its README)
```

## Architecture & Constraints

- Single Preact island (`HeroDemo`, `client:idle`); Home ~12 KB gzip JS, `/commands/` ~1.7 KB.
- Single stylesheet (`src/styles/global.css`), Readex Pro variable font (400–700, metric-matched fallback, CLS `0.000`), SVG icon sprite, `content-visibility: auto` on command rows.
- Design tokens: Editorial Neo-Brutalism — Dark `#120E10` / `#E58EA6` (default), Light `#F7F3EE` / `#8C1D40` (`src/assets/brand/README.md`).
- Motion: GPU-composited `transform`/`translate`/`opacity` + `pathLength="1"` SVG strokes, `@supports`-gated scroll timelines, off-screen SVG pause, `@view-transition`, full `prefers-reduced-motion: reduce` stop.
- Strict CSP: `scripts/csp-hashes.mjs` writes SHA-256 hashes (4 scripts, 2 styles) into `dist/_headers`; build fails on inline `style=` or `on*=`.
- Data: generated from bot source via `tools/website-data-generator/generate.py`; never hand-edit `src/data/*.json`.
