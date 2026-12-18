// @ts-check
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'astro/config';
import preact from '@astrojs/preact';
import sitemap from '@astrojs/sitemap';
import tailwindcss from '@tailwindcss/vite';

// Astro emits bundled `<script type="module" src>` tags in the HTML, which the browser evaluates
// before first paint. Loading them just after the first frame keeps the critical path to HTML + CSS.
// scripts/csp-hashes.mjs hashes this inline loader into the CSP after the build.
const deferredLoader = `<script>(function () {
  function start() {
    var placeholders = document.querySelectorAll('script[type="module"][data-src]');
    var remaining = placeholders.length;
    if (!remaining) {
      document.documentElement.dataset.booted = '1';
      return;
    }
    for (var i = 0; i < placeholders.length; i++) {
      (function (placeholder) {
        var script = document.createElement('script');
        script.type = 'module';
        script.src = placeholder.getAttribute('data-src');
        script.addEventListener('load', function () {
          remaining -= 1;
          if (remaining === 0) document.documentElement.dataset.booted = '1';
        });
        placeholder.parentNode.removeChild(placeholder);
        document.body.appendChild(script);
      })(placeholders[i]);
    }
  }
  function schedule() {
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        setTimeout(start, 0);
      });
    });
  }
  if (document.readyState === 'complete') schedule();
  else window.addEventListener('load', schedule, { once: true });
})();</script>`;

function deferModuleScripts() {
  return {
    name: 'defer-module-scripts',
    hooks: {
      'astro:build:done': (/** @type {{ dir: URL }} */ { dir }) => {
        const dist = fileURLToPath(dir);
        /** @param {string} folder @returns {Generator<string>} */
        function* htmlFiles(folder) {
          for (const entry of readdirSync(folder, { withFileTypes: true })) {
            const path = join(folder, entry.name);
            if (entry.isDirectory()) yield* htmlFiles(path);
            else if (entry.name.endsWith('.html')) yield path;
          }
        }
        for (const file of htmlFiles(dist)) {
          const html = readFileSync(file, 'utf8');
          let changed = false;
          const rewritten = html.replace(/<script type="module" src="([^"]+)"><\/script>/g, (_, src) => {
            changed = true;
            return `<script type="module" data-src="${src}"></script>`;
          });
          if (!changed) continue;
          writeFileSync(file, rewritten.replace('</body>', `${deferredLoader}</body>`));
        }
      },
    },
  };
}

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
    deferModuleScripts(),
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
