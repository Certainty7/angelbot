# Angel website

Static bilingual site for the Angel Discord bot: English at `/`, Arabic at `/ar/`. Astro 7 with
React-API islands on Preact and Tailwind 4. No adapter, no runtime backend, no client tracking.

```
website/
  src/
    pages/        English routes at the root, Arabic routes under pages/ar/
    layouts/      Base.astro: head, hreflang, theme boot, header and footer
    components/   .astro for static markup; .tsx only for the three islands
    i18n/         ui.ts (labels), home.ts (home page), content.ts (inner pages), permission-notes.ts
    data/         commands.json, invite.json, changelog.json, site.json (all generated)
    styles/       global.css: fonts, tokens, base, components, motion
    scripts/      site.ts (theme, menu), commands.ts (search, filter, copy)
    lib/          inline.ts (copy formatter), categories.ts (category icons)
    assets/brand/ mark, favicon and OG image sources (see its README)
  public/         fonts, icons, OG images, robots.txt, manifest, _headers, _redirects
  scripts/        build.sh (Pages entry point), csp-hashes.mjs, render-brand.mjs, lighthouse.sh
```

## Commands

```bash
cd website
npm ci
npm run dev        # local dev server
npm run build      # astro build, then CSP hashes into dist/_headers
npm run preview    # serve dist/
npm run typecheck  # astro check
npm run test:e2e   # Playwright, Chromium only, serves dist/ itself
npm run brand      # re-render favicons and OG images from src/assets/brand/
```

The deploy path is **`bash website/scripts/build.sh`** from the repository root: the exact
Cloudflare Pages command. It runs the data generator, `npm ci`, the build, then the publish-output
guards. CI runs the same script; do not add a second build path.

The suite lives in `tests/website/` (outside this package), so `test:e2e` sets `NODE_PATH` to this
directory's `node_modules`. In a container where browsers live outside the repo:

```bash
PLAYWRIGHT_BROWSERS_PATH="$HOME/.cache/ms-playwright" npm run test:e2e
```

## Routes

| Path | Page |
|---|---|
| `/`, `/commands/`, … | English, `dir="ltr"` |
| `/ar/`, `/ar/commands/`, … | Arabic, `dir="rtl"` |
| `/en/…` | 301 to the same page at the root (`public/_redirects`) |
| anything else | English `404.html`; the Arabic 404 is `/ar/404/` |

Every content page links its pair with `hreflang`; `x-default` is the English URL. The header and
footer switches keep the reader on the same page in the other language. Each language has its own
OG image and web manifest. The 404 pages are the exception: a missing URL has no translation, so
they carry no `hreflang`, and their switch opens the other language's home page.

## Islands and performance

Islands are written against the React API and run on Preact through its compatibility layer
(`@astrojs/preact` with `compat: true`; `react` and `react-dom` resolve to `@preact/compat`).
That keeps shadcn, React Bits and Magic UI code working as written while the browser loads about
16 KB of compressed JavaScript instead of about 72 KB for React DOM. They hydrate only where the page
is interactive:

| Island | Directive | Why |
|---|---|---|
| `HeroDemo` | `client:idle` | the live command preview; its first reply is server-rendered |
| `HeroGrid` | `client:media="(hover: hover) and (pointer: fine)"` | pointer-follow light on the hero grid; touch screens never load it |
| `SpotlightCard` | `client:visible` | cursor glow on the bento cards, below the fold |

Everything else is static HTML. Rules that keep it fast:

- **One stylesheet.** Every page links the same CSS file and nothing else blocks rendering. Do not
  add `<style>` blocks to components: Astro splits them into an extra render-blocking file. Put
  the rules in `src/styles/global.css`.
- **Fonts.** One variable font (Readex Pro), cut to weights 400–700, in a Latin and an Arabic
  subset, with `font-display: swap` and measured fallback metrics so the swap does not shift
  layout. The Latin file is preloaded everywhere and the Arabic one on Arabic pages.
- **Command catalogue.** Icons are drawn once per page in `IconSprite.astro` and reused with
  `<use>`; rows use `content-visibility: auto`, so rows off screen cost no style or layout work.
- **Motion.** Looping animations change only `transform` or `opacity`, so the compositor runs them
  without the main thread. Do not animate `background-position`, colours or sizes in a loop.
- **Navigation.** Speculation rules (eagerness `moderate`) prerender a same-site page just before
  its link is followed, so the next page is usually ready on click.
- No WebGL or canvas.

Run `bash website/scripts/lighthouse.sh` for mobile and desktop reports.

Content never waits for JavaScript: no section starts hidden, so nothing stays invisible with JS
off or during a fast scroll. `prefers-reduced-motion: reduce` turns every animation off.

## Data and accuracy

- `src/data/*.json` is generated from `cogs/`, `bot.py`, `angel/`, `CHANGELOG.md` and
  `CHANGELOG.ar.md` by `tools/website-data-generator/generate.py`. Never hand-edit it: the build
  regenerates it first, so a hand edit is overwritten, then `--check` fails if a second run differs.
  CI runs `generate.py --check` against the committed files, which catches stale data.
- No invented counts, testimonials or uptime claims. Catalogue and invite numbers come from the
  generated data; so do the media platforms and the confirmation window and words, which are read
  from `angel/`.

## Design system

The identity ("Halo") lives in `src/styles/global.css` as CSS custom properties: a near-black
blue base, a warm halo accent and a cool dawn accent, mirrored token for token in light mode.
Dark is the default. Tailwind provides the reset and utilities; components are plain CSS in
`@layer components`. Brand colours and type are documented in `src/assets/brand/README.md`.

Latin terms in Arabic copy must be marked with backticks; `src/lib/inline.ts` renders each
backtick span as `<bdi dir="ltr">`. Unmarked Latin text is not wrapped.

`components.json` configures the shadcn CLI with the React Bits and Magic UI registries. Components
taken from them are adapted to the site's tokens and CSP; nothing is imported at runtime.

## Themes

`src/scripts/theme-init.inline.js` is inlined at the top of `<head>` and applies the stored theme
before first paint, with no extra request; the CSP allows it by hash. Dark unless
`localStorage['angel-theme']` is `light`.

## Content Security Policy

`public/_headers` ships a strict CSP (`default-src 'self'`, no `unsafe-inline`). Astro emits a few
small inline blocks for the islands; `scripts/csp-hashes.mjs` adds their `sha256` hashes to the
policy in `dist/_headers` and fails the build on any inline `style=` attribute or `on*=` handler.
Components set dynamic values through `element.style.setProperty`, which the policy allows.
`tests/website/policy.spec.ts` loads pages under the built policy and fails on any violation.
