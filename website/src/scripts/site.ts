const THEME_KEY = 'angel-theme';
const root = document.documentElement;
type Theme = 'dark' | 'light';

function currentTheme(): Theme {
  return root.dataset.theme === 'light' ? 'light' : 'dark';
}

function syncThemeUi(): void {
  const theme = currentTheme();
  for (const button of document.querySelectorAll<HTMLButtonElement>('[data-theme-toggle]')) {
    // The name says what a press does; no aria-pressed, which would contradict a changing name.
    const label = theme === 'dark' ? button.dataset.labelLight : button.dataset.labelDark;
    if (label) button.setAttribute('aria-label', label);
  }
  const meta = document.querySelector<HTMLMetaElement>('meta[data-theme-color]');
  // The two colours live on the meta element (Base.astro), so theme-init.inline.js and this file share them.
  const color = meta?.dataset[theme];
  if (meta && color) meta.content = color;
}

function setupTheme(): void {
  syncThemeUi();
  for (const button of document.querySelectorAll<HTMLButtonElement>('[data-theme-toggle]')) {
    button.addEventListener('click', () => {
      const next: Theme = currentTheme() === 'dark' ? 'light' : 'dark';
      root.dataset.themeSwitching = '';
      root.dataset.theme = next;
      void getComputedStyle(root).color;
      requestAnimationFrame(() => {
        delete root.dataset.themeSwitching;
      });
      try {
        localStorage.setItem(THEME_KEY, next);
      } catch {
        /* storage can be unavailable; the theme still applies to this page */
      }
      syncThemeUi();
    });
  }
}

function setupMenu(): void {
  const header = document.querySelector<HTMLElement>('[data-site-header]');
  const toggle = header?.querySelector<HTMLButtonElement>('[data-menu-toggle]');
  const nav = header?.querySelector<HTMLElement>('[data-site-nav]');
  if (!header || !toggle || !nav) return;

  const setOpen = (open: boolean): void => {
    header.toggleAttribute('data-open', open);
    toggle.setAttribute('aria-expanded', String(open));
    const text = open ? toggle.dataset.labelClose : toggle.dataset.labelOpen;
    if (text) toggle.setAttribute('aria-label', text);
  };

  setOpen(false);
  toggle.addEventListener('click', () => setOpen(!header.hasAttribute('data-open')));
  for (const link of nav.querySelectorAll('a')) {
    link.addEventListener('click', () => setOpen(false));
  }
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && header.hasAttribute('data-open')) {
      setOpen(false);
      toggle.focus();
    }
  });
  document.addEventListener('click', (event) => {
    if (header.hasAttribute('data-open') && event.target instanceof Node && !header.contains(event.target)) {
      setOpen(false);
    }
  });
  window.matchMedia('(min-width: 1040px)').addEventListener('change', (event) => {
    if (event.matches) setOpen(false);
  });
}

function setupPipeline(): void {
  const pipelines = [...document.querySelectorAll<SVGElement>('svg.pipeline')];
  if (!pipelines.length) return;
  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) entry.target.setAttribute('data-in-view', 'true');
      else entry.target.removeAttribute('data-in-view');
    }
  }, { threshold: 0.05 });
  for (const svg of pipelines) observer.observe(svg);
}

export function initSite(): void {
  setupTheme();
  setupMenu();
  setupPipeline();
}
