// @ts-check
import { defineConfig } from 'astro/config';
import preact from '@astrojs/preact';
import sitemap from '@astrojs/sitemap';
import tailwindcss from '@tailwindcss/vite';

// Static site: `astro build` writes website/dist, which is what Cloudflare Pages publishes.
// No adapter, no SSR, no server runtime. The islands are written as React components and run on
// Preact's compatibility layer: same API, about a tenth of React DOM's size in the browser. Only
// the hero demo, the hero grid and the feature cards hydrate; everything else is HTML and CSS.
export default defineConfig({
  site: 'https://angel.aetherisnode.cloud',
  output: 'static',
  trailingSlash: 'always',
  // English lives at the root, Arabic under /ar/. Old /en/ links are redirected by public/_redirects.
  i18n: {
    defaultLocale: 'en',
    locales: ['en', 'ar'],
    routing: { prefixDefaultLocale: false },
  },
  integrations: [
    preact({ compat: true }),
    sitemap({
      filter: (page) => !page.includes('/404'),
      i18n: { defaultLocale: 'en', locales: { en: 'en', ar: 'ar' } },
    }),
  ],
  build: {
    format: 'directory',
    // External stylesheets keep the CSP small: only Astro's island runtime is inline, and
    // scripts/csp-hashes.mjs hashes it into dist/_headers after the build.
    inlineStylesheets: 'never',
  },
  compressHTML: true,
  vite: {
    plugins: [tailwindcss()],
    build: { assetsInlineLimit: 0 },
  },
});
