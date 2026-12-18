import { readFileSync } from 'node:fs';
import { test, expect } from '@playwright/test';
import { counterpart, open, sitePages, trackErrors } from './helpers';

const ORIGIN = 'https://angel.aetherisnode.cloud';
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
      expect(canonical).toBe(`${ORIGIN}${sitePage.path}`);
      expect(await page.locator('meta[property="og:image"]').getAttribute('content')).toBe(
        `${ORIGIN}/og-image-${sitePage.lang}.png`,
      );
      expect(await page.locator('meta[name="twitter:card"]').getAttribute('content')).toBe('summary_large_image');
      expect(await page.locator('link[rel="manifest"]').getAttribute('href')).toBe(
        sitePage.lang === 'ar' ? '/ar/site.webmanifest' : '/site.webmanifest',
      );

      // hreflang: both locales point at each other, and x-default is always the English URL.
      const english = sitePage.lang === 'en' ? sitePage.path : counterpart(sitePage.path);
      const arabic = sitePage.lang === 'ar' ? sitePage.path : counterpart(sitePage.path);
      expect(await page.locator('link[rel="alternate"][hreflang="en"]').getAttribute('href')).toBe(`${ORIGIN}${english}`);
      expect(await page.locator('link[rel="alternate"][hreflang="ar"]').getAttribute('href')).toBe(`${ORIGIN}${arabic}`);
      expect(await page.locator('link[rel="alternate"][hreflang="x-default"]').getAttribute('href')).toBe(
        `${ORIGIN}${english}`,
      );

      expect(errors).toEqual([]);
    });
  }
});

test('Arabic is native RTL with isolated Latin terms and one shared typeface', async ({ page }) => {
  await open(page, '/ar/');
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
  // Backticked Latin terms in the copy become <bdi dir="ltr">, never a bare bidi run.
  expect(await page.locator('main bdi[dir="ltr"]').count()).toBeGreaterThan(3);

  const style = await page.locator('.hero__title').evaluate((element) => {
    const computed = getComputedStyle(element);
    return { family: computed.fontFamily, spacing: computed.letterSpacing };
  });
  expect(style.family).toContain('Readex Pro');
  // Letter-spacing breaks Arabic joins; it must stay off for Arabic text.
  expect(['normal', '0px']).toContain(style.spacing);
  expect(await page.evaluate(() => document.fonts.check('600 40px "Readex Pro"', 'أنجل'))).toBe(true);
});

test('primary navigation, language switch, invite and footer', async ({ page }) => {
  const errors = trackErrors(page);
  await open(page, '/');

  const nav = page.getByRole('navigation', { name: 'Primary' });
  await nav.getByRole('link', { name: 'Commands' }).click();
  await expect(page).toHaveURL(/\/commands\/$/);
  await expect(page.locator('h1')).toContainText('Every registered command');

  // The header language switch keeps the reader on the same page in the mirror locale.
  await page.locator('header .lang-switch:visible').click();
  await expect(page).toHaveURL(/\/ar\/commands\/$/);
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar');
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
  await expect(page.locator('h1')).toContainText('كل أمر مسجَّل');

  await page.locator('header .lang-switch:visible').click();
  await expect(page).toHaveURL((url) => url.pathname === '/commands/');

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

for (const { path, confirm, cancel, done, cancelled } of [
  { path: '/', confirm: 'confirm', cancel: 'cancel', done: 'The confirmed action ran.', cancelled: 'Cancelled the pending action.' },
  { path: '/ar/', confirm: 'تأكيد', cancel: 'إلغاء', done: 'تم تنفيذ الإجراء المؤكد.', cancelled: 'ألغيت الإجراء المعلّق.' },
] as const) {
  test(`the hero preview switches commands and plays the confirmation (${path})`, async ({ page }) => {
    const errors = trackErrors(page);
    await open(page, path);
    const demo = page.locator('.demo');
    const tabs = demo.getByRole('tab');
    await expect(tabs).toHaveCount(3);
    await expect(tabs.first()).toHaveAttribute('aria-selected', 'true');
    // The first reply is server-rendered: the preview is never an empty box.
    await expect(demo.locator('.embed')).toBeVisible();

    // Wait for the island, then switch by keyboard: arrows follow the reading direction.
    await expect(demo.locator('[role="tablist"]')).toBeVisible();
    await page.waitForFunction(() => !document.querySelector('.demo')?.closest('astro-island')?.hasAttribute('ssr'));
    await tabs.first().focus();
    await page.keyboard.press(path === '/ar/' ? 'ArrowLeft' : 'ArrowRight');
    await expect(tabs.nth(1)).toHaveAttribute('aria-selected', 'true');
    await expect(tabs.nth(1)).toBeFocused();
    await expect(demo.locator('.msg__text')).toContainText(path === '/ar/' ? 'تم تثبيت المعلومة' : 'Pinned to your memory');

    await tabs.nth(2).click();
    await expect(demo.locator('.msg__text').last()).toContainText('BAN');
    // The reply shows in the channel and is announced once through the live region. Focus moves to
    // the next choice, so a keyboard user is not dropped on the page body.
    const live = demo.locator('[aria-live="polite"]');
    await demo.locator('.demo__choice', { hasText: confirm }).click();
    await expect(demo.locator('.msg__text', { hasText: done })).toBeVisible();
    await expect(live).toContainText(done);
    await expect(demo.locator('.demo__choice').first()).toBeFocused();

    await demo.locator('.demo__choice').last().click();
    await demo.locator('.demo__choice', { hasText: cancel }).click();
    await expect(demo.locator('.msg__text', { hasText: cancelled })).toBeVisible();
    await expect(live).toContainText(cancelled);

    expect(errors).toEqual([]);
  });
}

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

test('unknown route serves the English 404 with working exits', async ({ page }) => {
  const response = await page.goto('/this-page-does-not-exist/');
  expect(response?.status()).toBe(404);
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.locator('h1')).toContainText('no page');
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/);
  await page.locator('.not-found__actions').getByRole('link', { name: 'Home', exact: true }).click();
  await expect(page).toHaveURL(/127\.0\.0\.1:4321\/$/);
});

test('the Arabic 404 is Arabic and links back to the Arabic home', async ({ page }) => {
  await open(page, '/ar/404/');
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar');
  await expect(page.locator('h1')).toContainText('لا توجد صفحة');
  await page.locator('.not-found__actions').getByRole('link', { name: 'الصفحة الرئيسية', exact: true }).click();
  await expect(page).toHaveURL(/\/ar\/$/);
});

test('the skip link takes focus first', async ({ page }) => {
  await open(page, '/');
  await page.keyboard.press('Tab');
  await expect(page.locator('.skip-link')).toBeFocused();
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  for (const path of ['/', '/ar/']) {
    test(`every home section is complete and visible (${path})`, async ({ page }) => {
      const response = await page.goto(path);
      expect(response?.status()).toBe(200);
      await expect(page.locator('.hero__title')).toBeVisible();
      await expect(page.locator('.demo .embed')).toBeVisible();
      await expect(page.locator('.stats .stat')).toHaveCount(4);
      await expect(page.locator('.bento .feature')).toHaveCount(6);
      for (const selector of ['.bento .feature', '.flow__steps', '.trust', '.cta']) {
        const block = page.locator(selector).first();
        await block.scrollIntoViewIfNeeded();
        await expect(block).toBeVisible();
        expect(await block.evaluate((element) => getComputedStyle(element).opacity)).toBe('1');
      }
      const label = path === '/' ? 'Primary' : 'التنقّل الرئيسي';
      await expect(page.getByRole('navigation', { name: label })).toBeVisible();
    });
  }

  test('the catalogue is server-rendered, never fetched by the client', async ({ page }) => {
    await page.goto('/commands/');
    await expect(page.locator('[data-command]')).toHaveCount(commands.totals.all);
  });
});

test('fast scrolling never leaves a section hidden', async ({ page }) => {
  await open(page, '/');
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight / 2));
  for (const selector of ['.stats', '.bento', '.flow', '.trust', '.cta']) {
    expect(await page.locator(selector).first().evaluate((element) => getComputedStyle(element).opacity)).toBe('1');
  }
});

// The Editorial Neo-Brutalism redesign is tactile, not perpetual: the old glow animations
// (halo, release pill, hero checklist, shine border, shiny text) are gone from the DOM.
const REMOVED_DECOR = [
  '.hero__halo',
  '.release-pill',
  '.hero__note',
  '.shine-border',
  '.shiny-text',
  '.shiny-text__sweep',
] as const;

/** Computed transition durations arrive as a comma-separated list, in `s` or `ms`. */
function durationsInSeconds(value: string): number[] {
  return value.split(',').map((part) => {
    const trimmed = part.trim();
    const number = Number.parseFloat(trimmed);
    if (Number.isNaN(number)) return 0;
    return trimmed.endsWith('ms') ? number / 1000 : number;
  });
}

test.describe('default motion', () => {
  test.use({ reducedMotion: 'no-preference' });

  test('controls carry a compositor transition and decorative motion is gone', async ({ page }) => {
    await open(page, '/');
    for (const selector of REMOVED_DECOR) {
      await expect(page.locator(selector), selector).toHaveCount(0);
    }

    const button = page.locator('.hero__actions .btn--primary');
    await expect(button).toBeVisible();
    const transition = await button.evaluate((element) => {
      const style = getComputedStyle(element);
      return { property: style.transitionProperty, duration: style.transitionDuration };
    });
    expect(transition.property).toContain('transform');
    expect(Math.max(...durationsInSeconds(transition.duration))).toBeGreaterThan(0.01);
  });
});

test.describe('reduced motion', () => {
  test.use({ reducedMotion: 'reduce' });

  test('the hero and below-fold content settle without animation', async ({ page }) => {
    await open(page, '/');
    await expect(page.locator('.hero__title')).toBeVisible();

    const button = page.locator('.hero__actions .btn--primary');
    await expect(button).toBeVisible();
    const buttonMotion = await button.evaluate((element) => {
      const style = getComputedStyle(element);
      return { animation: style.animationName, duration: style.transitionDuration };
    });
    expect(Math.max(...durationsInSeconds(buttonMotion.duration))).toBeLessThanOrEqual(0.001);
    expect(buttonMotion.animation).toBe('none');

    for (const selector of ['.hero__title', '.bento .feature']) {
      const animation = await page
        .locator(selector)
        .first()
        .evaluate((element) => getComputedStyle(element).animationName);
      expect(animation, selector).toBe('none');
    }
    await expect(page.locator('.bento .feature').first()).toHaveCSS('opacity', '1');
  });
});

for (const { path, lang, first, arabic } of [
  { path: '/ar/how-it-works/', lang: 'ar', first: 'حدث من Discord', arabic: true },
  { path: '/how-it-works/', lang: 'en', first: 'Discord event', arabic: false },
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
