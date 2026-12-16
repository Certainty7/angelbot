import { expect, test } from '@playwright/test';

/**
 * Every internal link the site ships must resolve.
 *
 * This exists because of a real defect: the 404 pages passed their own slug into the header's
 * language switch, so the English 404 linked to `/404/` — a path the build never emits. Nothing failed,
 * because no test followed links; the page looked perfect and the link was dead. Collect the hrefs
 * the browser actually sees, then ask the server for each one.
 */
const SITE_ORIGIN = 'https://angel.aetherisnode.cloud';
const slugs = ['', 'features/', 'commands/', 'permissions/', 'how-it-works/', 'security/', 'privacy/', 'faq/', 'changelog/'];
const pages = [...slugs.map((slug) => `/${slug}`), ...slugs.map((slug) => `/ar/${slug}`), '/404.html', '/ar/404/'];

test('every internal link resolves', async ({ page, request }) => {
  const seen = new Set<string>();
  for (const path of pages) {
    await page.goto(path);
    const hrefs = await page.locator('a[href]').evaluateAll((nodes) =>
      nodes.map((node) => (node as HTMLAnchorElement).getAttribute('href') ?? ''),
    );
    for (const href of hrefs) {
      if (!href || href.startsWith('#')) continue;
      if (href.startsWith('mailto:') || href.startsWith('tel:')) continue;
      // Compare origins, not prefixes: `https://angel.aetherisnode.cloud.example` is external.
      const absolute = /^https?:/.test(href) ? new URL(href) : null;
      if (absolute && absolute.origin !== SITE_ORIGIN) continue;
      const url = absolute ? absolute.pathname + absolute.search : href;
      seen.add(url);
    }
  }

  expect(seen.size).toBeGreaterThan(10);
  const broken: string[] = [];
  for (const url of [...seen].sort()) {
    const response = await request.get(url);
    if (response.status() >= 400) broken.push(`${response.status()} ${url}`);
  }
  expect(broken).toEqual([]);
});

test('no advertised URL is one Cloudflare Pages redirects', async ({ page }) => {
  // Pages redirects `/x.html` to `/x` with a 308, so a canonical or hreflang that ends in .html
  // points at a redirect instead of the document. Measured on the live preview: /404.html -> 308.
  for (const path of pages) {
    await page.goto(path);
    const advertised = await page
      .locator('link[rel="canonical"], link[rel="alternate"][hreflang]')
      .evaluateAll((nodes) => nodes.map((node) => node.getAttribute('href') ?? ''));
    for (const href of advertised) {
      expect(href, `${path} advertises ${href}`).not.toMatch(/\.html$/);
    }
  }
});

test('the 404 pages advertise no translation pair and no .html canonical', async ({ page }) => {
  // A missing URL has no translation, so the 404s carry no hreflang. Their canonical must not end in
  // .html: Pages answers /404.html with a 308 to /404, so that canonical would point at a redirect.
  for (const path of ['/404.html', '/ar/404/']) {
    await page.goto(path);
    await expect(page.locator('link[rel="alternate"][hreflang]')).toHaveCount(0);
    const canonical = await page.locator('link[rel="canonical"]').getAttribute('href');
    expect(new URL(canonical!).pathname, path).not.toMatch(/\.html$/);
  }
});
