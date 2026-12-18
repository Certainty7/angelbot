import { expect, type Page } from '@playwright/test';

export type SitePage = { path: string; lang: 'ar' | 'en'; dir: 'rtl' | 'ltr'; title: RegExp };

// English is the root locale; Arabic lives under /ar/.
export const sitePages: SitePage[] = [
  { path: '/', lang: 'en', dir: 'ltr', title: /Angel/ },
  { path: '/features/', lang: 'en', dir: 'ltr', title: /Features/ },
  { path: '/commands/', lang: 'en', dir: 'ltr', title: /Commands/ },
  { path: '/permissions/', lang: 'en', dir: 'ltr', title: /Permissions/ },
  { path: '/how-it-works/', lang: 'en', dir: 'ltr', title: /How it works/ },
  { path: '/security/', lang: 'en', dir: 'ltr', title: /Security/ },
  { path: '/privacy/', lang: 'en', dir: 'ltr', title: /Privacy/ },
  { path: '/terms/', lang: 'en', dir: 'ltr', title: /Terms/ },
  { path: '/faq/', lang: 'en', dir: 'ltr', title: /FAQ/ },
  { path: '/changelog/', lang: 'en', dir: 'ltr', title: /Changelog/ },
  { path: '/ar/', lang: 'ar', dir: 'rtl', title: /أنجل/ },
  { path: '/ar/features/', lang: 'ar', dir: 'rtl', title: /المزايا/ },
  { path: '/ar/commands/', lang: 'ar', dir: 'rtl', title: /الأوامر/ },
  { path: '/ar/permissions/', lang: 'ar', dir: 'rtl', title: /الصلاحيات/ },
  { path: '/ar/how-it-works/', lang: 'ar', dir: 'rtl', title: /كيف يعمل/ },
  { path: '/ar/security/', lang: 'ar', dir: 'rtl', title: /الأمان/ },
  { path: '/ar/privacy/', lang: 'ar', dir: 'rtl', title: /الخصوصية/ },
  { path: '/ar/terms/', lang: 'ar', dir: 'rtl', title: /الشروط/ },
  { path: '/ar/faq/', lang: 'ar', dir: 'rtl', title: /الأسئلة/ },
  { path: '/ar/changelog/', lang: 'ar', dir: 'rtl', title: /سجل التغييرات/ },
];

/** The same page in the other locale: `/x/` <-> `/ar/x/`. */
export function counterpart(path: string): string {
  return path.startsWith('/ar/') ? path.slice(3) : `/ar${path}`;
}

/** Collects real console errors and uncaught page errors for a flow. */
export function trackErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });
  page.on('pageerror', (error) => errors.push(error.message));
  return errors;
}

export async function open(page: Page, path: string) {
  const response = await page.goto(path, { waitUntil: 'load' });
  await page.waitForSelector('html[data-booted="1"]');
  await page.evaluate(() => document.fonts.ready.then(() => true));
  return response;
}

export async function expectNoOverflow(page: Page): Promise<void> {
  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(metrics.scrollWidth, `horizontal overflow: ${metrics.scrollWidth} > ${metrics.clientWidth}`).toBeLessThanOrEqual(
    metrics.clientWidth + 1,
  );
}
