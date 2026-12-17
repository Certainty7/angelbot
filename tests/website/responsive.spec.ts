import { test, expect } from '@playwright/test';
import { expectNoOverflow, open } from './helpers';

const widths = [360, 390, 768, 1024, 1280, 1440, 1920];
const themes = ['dark', 'light'] as const;
const paths = ['/', '/ar/', '/commands/', '/ar/how-it-works/'];
// The header collapses into the menu below this width (see .menu-toggle in global.css).
const MENU_BREAKPOINT = 1040;

for (const theme of themes) {
  for (const width of widths) {
    test(`${theme} at ${width}px`, async ({ page }) => {
      await page.addInitScript((value) => localStorage.setItem('angel-theme', value), theme);
      await page.setViewportSize({ width, height: 900 });

      for (const path of paths) {
        await open(page, path);
        await expectNoOverflow(page);
        await expect(page.locator('h1')).toBeVisible();
        await expect(page.locator('.site-header')).toBeVisible();
        await expect(page.locator('html')).toHaveAttribute('data-theme', theme);

        const toggle = page.locator('[data-theme-toggle]');
        await expect(toggle).toBeVisible();
        const box = await toggle.boundingBox();
        expect(box?.width).toBeGreaterThanOrEqual(44);
        expect(box?.height).toBeGreaterThanOrEqual(44);

        if (width < MENU_BREAKPOINT) {
          await expect(page.locator('[data-menu-toggle]')).toBeVisible();
        } else {
          await expect(page.locator('[data-menu-toggle]')).toBeHidden();
          await expect(page.locator('[data-site-nav]')).toBeVisible();
        }
      }

      await open(page, '/');
      const body = await page.locator('body').evaluate((element) => getComputedStyle(element).backgroundColor);
      expect(body).toBe(theme === 'light' ? 'rgb(247, 243, 238)' : 'rgb(18, 14, 16)');

      if (width === 1920) {
        const container = await page.locator('main .shell').first().evaluate((element) => element.getBoundingClientRect().width);
        expect(container).toBeLessThanOrEqual(1200);
      }
    });
  }
}

test('the hero puts the copy first on mobile and beside the preview on desktop', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, '/');
  const copy = await page.locator('.hero__copy').boundingBox();
  const demo = await page.locator('.demo').boundingBox();
  expect(copy!.y + copy!.height).toBeLessThanOrEqual(demo!.y);
  // The headline and the primary action are inside the first screen on a phone.
  const invite = await page.locator('.hero__actions .btn--primary').boundingBox();
  expect(invite!.y + invite!.height).toBeLessThanOrEqual(844);

  for (const [path, rtl] of [['/', false], ['/ar/', true]] as const) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, path);
    const text = await page.locator('.hero__copy').boundingBox();
    const preview = await page.locator('.demo').boundingBox();
    // Side by side, copy on the reading-start side, with a real gutter.
    if (rtl) expect(text!.x).toBeGreaterThan(preview!.x + preview!.width);
    else expect(preview!.x).toBeGreaterThan(text!.x + text!.width);
    expect(Math.abs(text!.y - preview!.y)).toBeLessThan(300);
  }
});

// The headline uses the brand face and keeps its measured shape at every desktop width. A fallback
// face keeps the page working and quietly drops the identity; a token or copy change moves lines.
const HEADLINE_LINES: Record<string, Record<number, number>> = {
  '/': { 1024: 3, 1280: 3, 1440: 3 },
  '/ar/': { 1024: 3, 1280: 3, 1440: 3 },
};
for (const [path, byWidth] of Object.entries(HEADLINE_LINES)) {
  for (const [width, expected] of Object.entries(byWidth).map(([w, n]) => [Number(w), n])) {
    test(`hero headline ${path} sets on ${expected} lines at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await open(page, path);
      const shape = await page.locator('.hero__title').evaluate((element) => {
        const style = getComputedStyle(element);
        const lineHeight = Number.parseFloat(style.lineHeight);
        return {
          lines: Math.round(element.getBoundingClientRect().height / lineHeight),
          family: style.fontFamily.toLowerCase(),
        };
      });
      expect(shape.lines).toBe(expected);
      expect(shape.family).toContain('readex pro');
      expect(await page.evaluate(() => document.fonts.check('700 56px "Readex Pro"'))).toBe(true);
    });
  }
}
