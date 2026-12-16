import { test, expect } from '@playwright/test';
import { open } from './helpers';

const DARK = 'rgb(8, 9, 14)';
const LIGHT = 'rgb(247, 246, 241)';

test('dark is the default, the toggle switches to light, and the choice persists', async ({ page }) => {
  await open(page, '/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(page.locator('body')).toHaveCSS('background-color', DARK);
  expect(await page.locator('meta[data-theme-color]').getAttribute('content')).toBe('#08090E');

  const toggle = page.locator('[data-theme-toggle]');
  // The name states what a press does; there is no pressed state to contradict it.
  await expect(toggle).not.toHaveAttribute('aria-pressed');
  await expect(toggle).toHaveAttribute('aria-label', 'Switch to light theme');
  await toggle.click();

  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await expect(page.locator('body')).toHaveCSS('background-color', LIGHT);
  expect(await page.evaluate(() => localStorage.getItem('angel-theme'))).toBe('light');
  await expect(toggle).toHaveAttribute('aria-label', 'Switch to dark theme');
  expect(await page.locator('meta[data-theme-color]').getAttribute('content')).toBe('#F7F6F1');

  // The next document applies the stored theme on load, in either locale.
  await open(page, '/ar/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await expect(page.locator('body')).toHaveCSS('background-color', LIGHT);

  await page.locator('[data-theme-toggle]').click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  expect(await page.evaluate(() => localStorage.getItem('angel-theme'))).toBe('dark');
});

test('a light system preference does not override the dark default', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light' });
  await open(page, '/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
});

test('a stored light preference wins on load, from a blocking head script', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('angel-theme', 'light'));
  await page.emulateMedia({ colorScheme: 'dark' });
  await open(page, '/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  expect(await page.locator('meta[data-theme-color]').getAttribute('content')).toBe('#F7F6F1');
  // Before first paint means a classic script in <head>: no async, defer or module.
  const init = page.locator('head > script[src="/theme-init.js"]');
  await expect(init).toHaveCount(1);
  expect(await init.evaluate((s: HTMLScriptElement) => s.async || s.defer || s.type === 'module')).toBe(false);
});
