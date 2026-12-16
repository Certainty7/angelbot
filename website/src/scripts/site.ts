const THEME_KEY = 'angel-theme';
const root = document.documentElement;
const THEME_COLOR = { dark: '#08090E', light: '#F7F6F1' } as const;

type Theme = keyof typeof THEME_COLOR;

function currentTheme(): Theme {
  return root.dataset.theme === 'light' ? 'light' : 'dark';
}

function syncThemeUi(): void {
  const theme = currentTheme();
  for (const button of document.querySelectorAll<HTMLButtonElement>('[data-theme-toggle]')) {
    button.setAttribute('aria-pressed', String(theme === 'dark'));
    const label = theme === 'dark' ? button.dataset.labelLight : button.dataset.labelDark;
    if (label) button.setAttribute('aria-label', label);
  }
  const meta = document.querySelector<HTMLMetaElement>('meta[data-theme-color]');
  if (meta) meta.content = THEME_COLOR[theme];
}

function setupTheme(): void {
  syncThemeUi();
  for (const button of document.querySelectorAll<HTMLButtonElement>('[data-theme-toggle]')) {
    button.addEventListener('click', () => {
      const next: Theme = currentTheme() === 'dark' ? 'light' : 'dark';
      root.dataset.theme = next;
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

export function initSite(): void {
  setupTheme();
  setupMenu();
}
