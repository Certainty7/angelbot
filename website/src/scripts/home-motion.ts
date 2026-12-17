function onVisible(fn: () => void): void {
  if ((document as Document & { prerendering?: boolean }).prerendering) {
    document.addEventListener('prerenderingchange', fn, { once: true });
  } else {
    fn();
  }
}

function setupCounters(): void {
  const els = [...document.querySelectorAll<HTMLElement>('[data-count]')];
  if (!els.length || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const active: { el: HTMLElement; target: number; start: number }[] = [];
  let raf = 0;
  const tick = (now: number): void => {
    for (let i = active.length - 1; i >= 0; i--) {
      const item = active[i];
      if (item.start < 0) item.start = now;
      const p = Math.min((now - item.start) / 520, 1);
      item.el.textContent = String(Math.round(item.target * (1 - Math.pow(1 - p, 4))));
      if (p >= 1) {
        item.el.textContent = String(item.target);
        item.el.closest<HTMLElement>('.stat')?.setAttribute('data-locked', 'true');
        active.splice(i, 1);
      }
    }
    raf = active.length ? requestAnimationFrame(tick) : 0;
  };
  onVisible(() => {
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        const el = entry.target as HTMLElement;
        observer.unobserve(el);
        const target = Number(el.dataset.count);
        if (!Number.isFinite(target) || target <= 0) continue;
        active.push({ el, target, start: -1 });
        if (!raf) raf = requestAnimationFrame(tick);
      }
    }, { threshold: 0.25 });
    for (const el of els) observer.observe(el);
  });
}

function setupVault(): void {
  const root = document.querySelector<HTMLElement>('[data-vault-root]');
  const ring = root?.querySelector<HTMLElement>('.flow__ring');
  if (!root || !ring) return;
  for (const step of root.querySelectorAll<HTMLElement>('.flow__step[data-step]')) {
    const id = step.dataset.step ?? '';
    const on = (): void => {
      ring.dataset.activeStep = id;
      step.dataset.active = 'true';
    };
    const off = (): void => {
      if (ring.dataset.activeStep !== id) return;
      ring.dataset.activeStep = '0';
      delete step.dataset.active;
    };
    for (const ev of ['pointerenter', 'focus']) step.addEventListener(ev, on, { passive: true });
    for (const ev of ['pointerleave', 'blur']) step.addEventListener(ev, off, { passive: true });
  }
  let timer = 0;
  root.addEventListener('click', (event) => {
    const pill = event.target instanceof Element && event.target.closest<HTMLElement>('.word-pill[data-vault-action]');
    if (!pill) return;
    const state = pill.dataset.vaultAction === 'confirm' ? 'confirmed' : 'cancelled';
    if (ring.dataset.vault === 'confirmed' || ring.dataset.vault === 'cancelled') {
      ring.dataset.vault = 'idle';
      void ring.offsetWidth;
    }
    ring.dataset.vault = state;
    window.clearTimeout(timer);
    timer = window.setTimeout(() => {
      ring.dataset.vault = 'idle';
    }, 1600);
  });
}

export function initHomeMotion(): void {
  setupCounters();
  setupVault();
}
