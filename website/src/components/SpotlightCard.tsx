import { useEffect, useRef, type ReactNode } from 'react';

/*
 * Pointer spotlight for a card. Adapted from React Bits' "Spotlight Card" (reactbits.dev, MIT + Commons
 * Clause): kept the idea of a soft light that follows the pointer plus a brighter rim, dropped the
 * grain, ambient drift, beam shape and per-theme palettes. Colours come from CSS (--spot), and the
 * position is written through CSSOM custom properties, never a style attribute, so the CSP needs no
 * 'unsafe-inline'.
 *
 * Children are server-rendered Astro content, so the card reads the same without JavaScript.
 */

type Props = { children?: ReactNode; className?: string };

export default function SpotlightCard({ children, className }: Props) {
  const card = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = card.current;
    if (!node || !window.matchMedia('(hover: hover) and (pointer: fine)').matches) return;
    let frame = 0;
    let x = 0;
    let y = 0;
    const paint = () => {
      frame = 0;
      node.style.setProperty('--spot-x', `${x}px`);
      node.style.setProperty('--spot-y', `${y}px`);
    };
    const onMove = (event: PointerEvent) => {
      const box = node.getBoundingClientRect();
      x = event.clientX - box.left;
      y = event.clientY - box.top;
      if (!frame) frame = requestAnimationFrame(paint);
    };
    const onEnter = () => node.setAttribute('data-lit', '');
    const onLeave = () => node.removeAttribute('data-lit');
    node.addEventListener('pointermove', onMove, { passive: true });
    node.addEventListener('pointerenter', onEnter);
    node.addEventListener('pointerleave', onLeave);
    return () => {
      node.removeEventListener('pointermove', onMove);
      node.removeEventListener('pointerenter', onEnter);
      node.removeEventListener('pointerleave', onLeave);
      cancelAnimationFrame(frame);
    };
  }, []);

  return (
    <div ref={card} className={className ? `spot-card ${className}` : 'spot-card'}>
      <span className="spot-card__light" aria-hidden="true" />
      <span className="spot-card__border" aria-hidden="true" />
      <span className="spot-card__edge" aria-hidden="true" />
      {children}
    </div>
  );
}
