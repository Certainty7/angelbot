import { readFileSync } from 'node:fs';
import { test, expect } from '@playwright/test';
import { open, sitePages, trackErrors } from './helpers';

const commands = JSON.parse(readFileSync('src/data/commands.json', 'utf8')) as {
  totals: { all: number };
};

test.describe('pages', () => {
  for (const sitePage of sitePages) {
    test(`${sitePage.path} renders in ${sitePage.lang}`, async ({ page }) => {
      const errors = trackErrors(page);
      const response = await open(page, sitePage.path);

      expect(response?.status()).toBe(200);
      await expect(page.locator('html')).toHaveAttribute('lang', sitePage.lang);
      await expect(page.locator('html')).toHaveAttribute('dir', sitePage.dir);
      await expect(page).toHaveTitle(sitePage.title);
      await expect(page.locator('h1')).toHaveCount(1);
      await expect(page.locator('main#main')).toHaveCount(1);

      const canonical = await page.locator('link[rel="canonical"]').getAttribute('href');
      expect(canonical).toBe(`https://angel.aetherisnode.cloud${sitePage.path}`);
      expect(await page.locator('meta[property="og:image"]').getAttribute('content')).toBe(
        `https://angel.aetherisnode.cloud/${sitePage.lang === 'ar' ? 'og-image.png' : 'og-image-en.png'}`,
      );
      expect(await page.locator('meta[name="twitter:card"]').getAttribute('content')).toBe('summary_large_image');
      expect(await page.locator('link[rel="manifest"]').getAttribute('href')).toBe('/site.webmanifest');
      expect(await page.locator('link[rel="alternate"][hreflang="x-default"]').count()).toBe(1);

      expect(errors).toEqual([]);
    });
  }
});

test('Arabic is native RTL with isolated Latin terms and Arabic typography', async ({ page }) => {
  await open(page, '/');
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
  // Backticked Latin terms in the copy become <bdi dir="ltr">, never a bare bidi run.
  expect(await page.locator('main bdi[dir="ltr"]').count()).toBeGreaterThan(3);

  const heading = page.locator('.hero__title');
  const style = await heading.evaluate((element) => {
    const computed = getComputedStyle(element);
    return { family: computed.fontFamily, spacing: computed.letterSpacing };
  });
  expect(style.family).toContain('Amiri');
  expect(['normal', '0px']).toContain(style.spacing);
});

test('primary navigation, language switch, invite and footer', async ({ page }) => {
  const errors = trackErrors(page);
  await open(page, '/');

  const nav = page.getByRole('navigation', { name: 'التنقّل الرئيسي' });
  await nav.getByRole('link', { name: 'الأوامر' }).click();
  await expect(page).toHaveURL(/\/commands\/$/);
  await expect(page.locator('h1')).toContainText('كل أمر مسجَّل');

  // The header language switch keeps the reader on the same page in the mirror locale.
  await page.locator('header .lang-switch:visible').click();
  await expect(page).toHaveURL(/\/en\/commands\/$/);
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.locator('html')).toHaveAttribute('dir', 'ltr');

  await page.locator('header .lang-switch:visible').click();
  await expect(page).toHaveURL(/\/commands\/$/);

  // Every invite link points at the live application, asks for scopes only, and never
  // requests Administrator (bit 3). A mask with that bit is a real security bug.
  const invite = page.locator('header a[href*="discord.com/oauth2/authorize"]').first();
  const href = await invite.getAttribute('href');
  expect(href).toBeTruthy();
  const url = new URL(href as string);
  expect(url.searchParams.get('client_id')).toBe('1559932443102941284');
  expect(url.searchParams.get('scope')).toBe('bot applications.commands');
  const mask = BigInt(url.searchParams.get('permissions') as string);
  expect(mask & 8n).toBe(0n);

  // The footer carries the legal/trust links and the repository.
  await expect(page.locator('footer a[href="https://github.com/Certainty7/angelbot"]')).toHaveCount(1);
  await expect(page.locator('footer a[href$="/privacy/"]').first()).toBeVisible();

  expect(errors).toEqual([]);
});

test('FAQ opens by mouse and by keyboard', async ({ page }) => {
  await open(page, '/faq/');
  const first = page.locator('.faq__item').first();
  await expect(first).not.toHaveAttribute('open', '');
  await first.locator('summary').click();
  await expect(first).toHaveAttribute('open', '');
  await expect(first.locator('.faq__a')).toBeVisible();

  const second = page.locator('.faq__item').nth(1);
  await second.locator('summary').focus();
  await page.keyboard.press('Enter');
  await expect(second).toHaveAttribute('open', '');
});

test('unknown route serves the Arabic 404 with working exits', async ({ page }) => {
  const response = await page.goto('/this-page-does-not-exist/');
  expect(response?.status()).toBe(404);
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar');
  await expect(page.locator('h1')).toContainText('غير موجودة');
  await page.locator('.not-found__actions').getByRole('link', { name: 'الصفحة الرئيسية', exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
});

test('the skip link takes focus first', async ({ page }) => {
  await open(page, '/');
  await page.keyboard.press('Tab');
  await expect(page.locator('.skip-link')).toBeFocused();
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('the content is complete and visible without an observer', async ({ page }) => {
    const response = await page.goto('/');
    expect(response?.status()).toBe(200);
    await expect(page.locator('.rows').first()).toBeVisible();
    expect(await page.locator('.rows').first().evaluate((element) => getComputedStyle(element).opacity)).toBe('1');
    await expect(
      page.getByRole('navigation', { name: 'التنقّل الرئيسي' }).getByRole('link', { name: 'الأوامر' }),
    ).toBeVisible();

    // The catalogue is server-rendered, never fetched by the client.
    await page.goto('/commands/');
    await expect(page.locator('[data-command]')).toHaveCount(commands.totals.all);
  });
});

test.describe('reduced motion', () => {
  test.use({ reducedMotion: 'reduce' });

  test('the hero and below-fold content settle without animation', async ({ page }) => {
    await open(page, '/');
    await expect(page.locator('.hero__title')).toBeVisible();
    await expect(page.locator('.aperture .sheen')).toBeHidden();
    expect(await page.locator('.hero__line').first().evaluate((element) => getComputedStyle(element).animationName)).toBe(
      'none',
    );
    // Revealed blocks must not depend on an observer when motion is off.
    await expect(page.locator('.rows').first()).toHaveCSS('opacity', '1');
    await expect(page.locator('.rows').first()).toBeVisible();
  });
});

for (const { path, lang, first, arabic } of [
  { path: '/how-it-works/', lang: 'ar', first: 'حدث من Discord', arabic: true },
  { path: '/en/how-it-works/', lang: 'en', first: 'Discord event', arabic: false },
] as const) {
  test(`the pipeline diagram reads in ${lang} and stays inside its canvas`, async ({ page }) => {
    await open(page, path);
    const diagram = page.locator('svg.pipeline');
    await expect(diagram.locator('.stage__title').first()).toHaveText(first);

    const layout = await diagram.evaluate((svg: SVGSVGElement) => {
      const width = svg.viewBox.baseVal.width;
      const toCanvas = (text: SVGTextElement) => {
        const box = text.getBBox();
        const matrix = svg.getScreenCTM()!.inverse().multiply(text.getScreenCTM()!);
        const left = new DOMPoint(box.x, box.y).matrixTransform(matrix).x;
        return { left, right: left + box.width };
      };
      const texts = [...svg.querySelectorAll<SVGTextElement>('text')];
      const stages = [...svg.querySelectorAll<SVGTextElement>('.stage__num')].map(toCanvas);
      return {
        overflow: texts.filter((t) => { const b = toCanvas(t); return b.left < 0 || b.right > width; }).map((t) => t.textContent),
        firstIsLeftOfLast: stages[0].left < stages[stages.length - 1].left,
        copy: texts.map((t) => t.textContent ?? '').join(' '),
      };
    });

    expect(layout.overflow).toEqual([]);
    // Stage 1 sits where the page starts reading: the right edge in Arabic, the left edge in English.
    expect(layout.firstIsLeftOfLast).toBe(!arabic);
    expect(/[؀-ۿ]/.test(layout.copy)).toBe(arabic);
  });
}
