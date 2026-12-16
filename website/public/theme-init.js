/*
 * Theme bootstrap, loaded synchronously in <head> so the stored theme applies before the first
 * paint. Dark is the default face; a visitor who picked light keeps it. External rather than
 * inline so the CSP needs no hash for it (see public/_headers).
 */
(() => {
  const root = document.documentElement;
  root.classList.add('js');
  let theme = 'dark';
  try {
    if (localStorage.getItem('angel-theme') === 'light') theme = 'light';
  } catch {
    /* storage blocked: keep the default */
  }
  root.dataset.theme = theme;
  const meta = document.querySelector('meta[data-theme-color]');
  // The colours are read from the meta element (Base.astro), the one place they are defined.
  const color = meta && meta.getAttribute(theme === 'light' ? 'data-light' : 'data-dark');
  if (color) meta.setAttribute('content', color);
})();
