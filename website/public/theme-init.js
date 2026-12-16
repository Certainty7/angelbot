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
  if (meta) meta.setAttribute('content', theme === 'light' ? '#F7F6F1' : '#08090E');
})();
