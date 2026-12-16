import { readFileSync } from 'node:fs';
import { test, expect } from '@playwright/test';
import { counterpart, open } from './helpers';

// `astro preview` serves dist/ but ignores the Cloudflare files, so these tests read the
// built `_redirects` and `_headers` and apply them the way Cloudflare Pages does.

type Rule = { from: string; to: string; status: number };

const redirects: Rule[] = readFileSync('dist/_redirects', 'utf8')
  .split('\n')
  .map((line) => line.trim())
  .filter((line) => line && !line.startsWith('#'))
  .map((line) => {
    const [from, to, status] = line.split(/\s+/);
    return { from, to, status: Number(status) };
  });

function resolve(path: string): Rule & { target: string } {
  for (const rule of redirects) {
    if (rule.from === path) return { ...rule, target: rule.to };
    if (rule.from.endsWith('/*') && path.startsWith(rule.from.slice(0, -1))) {
      const splat = path.slice(rule.from.length - 1);
      return { ...rule, target: rule.to.replace(':splat', splat) };
    }
  }
  throw new Error(`no redirect matches ${path}`);
}

test('the old /en/ locale redirects permanently to the root English pages', async ({ request }) => {
  for (const [from, to] of [
    ['/en', '/'],
    ['/en/', '/'],
    ['/en/commands/', '/commands/'],
    ['/en/how-it-works/', '/how-it-works/'],
  ]) {
    const rule = resolve(from);
    expect(rule.status, from).toBe(301);
    expect(rule.target, from).toBe(to);
    // The target is a real page, not a redirect into a 404.
    const response = await request.get(rule.target);
    expect(response.status(), rule.target).toBe(200);
    expect(await response.text()).toContain('lang="en"');
  }
});

const headersFile = readFileSync('dist/_headers', 'utf8');
const policy = headersFile
  .split('\n')
  .find((line) => line.trim().startsWith('Content-Security-Policy:'))!
  .replace(/^\s*Content-Security-Policy:\s*/, '')
  // The preview runs on plain http; upgrading would break every request locally.
  .replace(/;\s*upgrade-insecure-requests/, '');

test('the built CSP carries hashes for the inline island loader and no unsafe-inline', () => {
  expect(policy).toMatch(/script-src 'self'( 'sha256-[A-Za-z0-9+/=]+')+/);
  expect(policy).toMatch(/style-src 'self'( 'sha256-[A-Za-z0-9+/=]+')+/);
  expect(policy).not.toContain('unsafe-inline');
  expect(policy).not.toContain('unsafe-eval');
});

for (const path of ['/', '/ar/', '/commands/', '/ar/how-it-works/']) {
  test(`${path} runs under the production CSP without a single violation`, async ({ page }) => {
    await page.route('**/*', async (route) => {
      const response = await route.fetch();
      const type = response.headers()['content-type'] ?? '';
      if (!type.includes('text/html')) return route.fulfill({ response });
      return route.fulfill({ response, headers: { ...response.headers(), 'content-security-policy': policy } });
    });

    const violations: string[] = [];
    page.on('console', (message) => {
      if (/Content Security Policy|Refused to/i.test(message.text())) violations.push(message.text());
    });
    await page.addInitScript(() => {
      document.addEventListener('securitypolicyviolation', (event) => {
        console.error(`Refused to load (CSP): ${event.violatedDirective} ${event.blockedURI}`);
      });
    });

    await open(page, path);
    // Scroll the page through once so every client:visible island hydrates under the policy.
    for (let y = 0; y < (await page.evaluate(() => document.documentElement.scrollHeight)); y += 500) {
      await page.evaluate((top) => window.scrollTo(0, top), y);
      await page.waitForTimeout(50);
    }
    await page.waitForFunction(() => !document.querySelector('astro-island[ssr]'));
    await page.evaluate(() => window.scrollTo(0, 0));

    // Exercise the interactive parts so every dynamic style write happens under the policy.
    if (await page.locator('.demo').count()) {
      await page.locator('.demo [role="tab"]').nth(3).click();
      await page.locator('.demo__choice').first().click();
    }
    if (path.endsWith('/commands/')) {
      await page.locator('[data-command-search]').fill('ban');
    }
    await page.locator('[data-theme-toggle]').first().click();
    await page.mouse.move(400, 300);
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await page.waitForTimeout(300);

    expect(violations).toEqual([]);
  });
}

test('the sitemap lists both locales with hreflang pairs and no /en/ or 404 URLs', () => {
  const xml = readFileSync('dist/sitemap-0.xml', 'utf8');
  const locs = [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => new URL(match[1]).pathname);
  expect(locs).toContain('/');
  expect(locs).toContain('/ar/');
  // Every English URL has its Arabic twin, and the other way round.
  const arabic = locs.filter((path) => path.startsWith('/ar/'));
  const english = locs.filter((path) => !path.startsWith('/ar/'));
  expect(arabic.length).toBe(english.length);
  for (const path of english) expect(locs, path).toContain(counterpart(path));
  expect(locs.some((path) => path.startsWith('/en'))).toBe(false);
  expect(locs.some((path) => path.includes('404'))).toBe(false);
  expect(xml).toContain('hreflang="ar" href="https://angel.aetherisnode.cloud/ar/commands/"');
});
