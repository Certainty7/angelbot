function onVisible(fn: () => void): void {
  if ((document as Document & { prerendering?: boolean }).prerendering) {
    document.addEventListener('prerenderingchange', fn, { once: true });
  } else {
    fn();
  }
}

function setupCounters(): void {
  const els = [...document.querySelectorAll<HTMLElement>('[data-count]')];
  if (!els.length) return;
  const settle = (el: HTMLElement, target: number): void => {
    el.textContent = String(target);
    el.closest<HTMLElement>('.stat')?.setAttribute('data-locked', 'true');
  };
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    for (const el of els) {
      const target = Number(el.dataset.count);
      if (Number.isFinite(target)) settle(el, target);
    }
    return;
  }

  const active: { el: HTMLElement; target: number; start: number }[] = [];
  let raf = 0;
  let observer: IntersectionObserver | undefined;
  const finish = (item: { el: HTMLElement; target: number }): void => {
    settle(item.el, item.target);
    observer?.unobserve(item.el);
  };
  const tick = (now: number): void => {
    for (let i = active.length - 1; i >= 0; i--) {
      const item = active[i];
      if (item.start < 0) item.start = now;
      const p = Math.min((now - item.start) / 520, 1);
      item.el.textContent = String(Math.round(item.target * (1 - Math.pow(1 - p, 4))));
      if (p >= 1) {
        finish(item);
        active.splice(i, 1);
      }
    }
    raf = active.length ? requestAnimationFrame(tick) : 0;
  };
  const settleActive = (): void => {
    for (const item of active) finish(item);
    active.length = 0;
    if (raf) {
      cancelAnimationFrame(raf);
      raf = 0;
    }
  };
  window.addEventListener('pageswap', settleActive);
  window.addEventListener('pagehide', settleActive);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) settleActive();
  });

  onVisible(() => {
    observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const el = entry.target as HTMLElement;
        const target = Number(el.dataset.count);
        if (!Number.isFinite(target) || target <= 0) {
          observer?.unobserve(el);
          continue;
        }
        const index = active.findIndex((item) => item.el === el);
        if (entry.isIntersecting) {
          if (index >= 0) continue;
          active.push({ el, target, start: -1 });
          if (!raf) raf = requestAnimationFrame(tick);
        } else if (index >= 0) {
          // Settle on exit so rapid scrolling can never leave a counter frozen mid-tick.
          finish(active[index]);
          active.splice(index, 1);
        }
      }
    }, { threshold: 0.25 });
    for (const el of els) observer.observe(el);
  });
}

function setupRingMarker(): void {
  const rings = [...document.querySelectorAll<HTMLElement>('.confirm-ring')];
  if (!rings.length) return;
  onVisible(() => {
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        entry.target.classList.toggle('is-offscreen', !entry.isIntersecting);
      }
    });
    for (const ring of rings) observer.observe(ring);
  });
}

function setupVault(): void {
  const root = document.querySelector<HTMLElement>('[data-vault-root]');
  const ring = root?.querySelector<HTMLElement>('.flow__ring');
  if (!root || !ring) return;
  const stamp = ring.querySelector<HTMLElement>('.confirm-stamp');
  const setStamp = (state: 'idle' | 'confirm' | 'cancel'): void => {
    if (!stamp) return;
    stamp.dataset.confirmState = 'idle';
    stamp.classList.remove('confirm-stamp--confirm', 'confirm-stamp--cancel');
    if (state === 'idle') {
      stamp.textContent = '✓';
      return;
    }
    stamp.textContent = state === 'confirm' ? '✓' : '✕';
    void stamp.offsetWidth;
    stamp.dataset.confirmState = state;
    stamp.classList.add(state === 'confirm' ? 'confirm-stamp--confirm' : 'confirm-stamp--cancel');
  };
  for (const step of root.querySelectorAll<HTMLElement>('.flow__step[data-step]')) {
    const id = step.dataset.step ?? '';
    const on = (): void => {
      ring.dataset.activeStep = id;
      step.dataset.active = 'true';
    };
    const off = (): void => {
      delete step.dataset.active;
      if (ring.dataset.activeStep === id) ring.dataset.activeStep = '0';
    };
    step.addEventListener('pointerenter', on, { passive: true });
    step.addEventListener('pointerleave', off, { passive: true });
  }
  const status = root.querySelector<HTMLElement>('[data-vault-status]');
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
    setStamp(state === 'confirmed' ? 'confirm' : 'cancel');
    if (status) {
      status.textContent = state === 'confirmed'
        ? (status.dataset.msgConfirmed ?? '')
        : (status.dataset.msgCancelled ?? '');
    }
    window.clearTimeout(timer);
    timer = window.setTimeout(() => {
      ring.dataset.vault = 'idle';
      setStamp('idle');
      if (status) status.textContent = '';
    }, 1600);
  });
}

export function initHomeMotion(): void {
  setupCounters();
  setupRingMarker();
  setupVault();
}
