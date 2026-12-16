// Renders the raster brand files in public/ from the sources in src/assets/brand/.
// Usage: node scripts/render-brand.mjs   (set CHROMIUM_PATH to use a specific Chromium build)
// The command count on the share cards is read from src/data/commands.json, so rerun this after
// the command list changes.
import { readFileSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chromium } from '@playwright/test';

const root = fileURLToPath(new URL('..', import.meta.url));
const brand = `${root}src/assets/brand/`;
const out = `${root}public/`;
const total = JSON.parse(readFileSync(`${root}src/data/commands.json`, 'utf8')).totals.all;

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
try {
  for (const lang of ['en', 'ar']) {
    const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
    await page.goto(`${pathToFileURL(`${brand}og.src.html`).href}?lang=${lang}`);
    await page.evaluate((n) => {
      for (const b of document.querySelectorAll('.pill b')) b.textContent = String(n);
    }, total);
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: `${out}og-image-${lang}.png` });
    await page.close();
  }
  const svg = readFileSync(`${brand}favicon.svg`, 'utf8');
  for (const size of [32, 180, 192, 512]) {
    const page = await browser.newPage({ viewport: { width: size, height: size } });
    await page.setContent(
      `<style>html,body{margin:0;background:transparent}svg{display:block;width:${size}px;height:${size}px}</style>${svg}`,
    );
    const name = size >= 192 ? `icon-${size}.png` : `favicon-${size}.png`;
    await page.screenshot({ path: `${out}${name}`, omitBackground: true });
    await page.close();
  }
} finally {
  await browser.close();
}
console.log('brand files written to public/');
