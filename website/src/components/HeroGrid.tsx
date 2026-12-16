import { useEffect, useId, useRef } from 'react';

/*
 * Hero background grid. Adapted from Magic UI's "Interactive Grid Pattern" (magicui.design, MIT):
 * the original draws one <rect> per cell and re-renders React state on hover; this version draws the
 * grid as a single SVG <pattern> and moves three highlight cells by attribute, so a pointer move costs
 * one attribute write per animation frame and no React render.
 *
 * The SVG is server-rendered, so the grid shows without JavaScript. Hydration is limited to fine
 * pointers (client:media in Hero.astro); touch screens keep the static grid.
 */

const CELL = 44;
const TRAIL = 3;

export default function HeroGrid() {
  const id = useId().replace(/:/g, '');
  const svg = useRef<SVGSVGElement>(null);

  useEffect(() => {
    const node = svg.current;
    const host = node?.closest<HTMLElement>('[data-hero]');
    // Reduced motion keeps the static grid: the trail is movement that follows the pointer.
    if (!node || !host || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const cells = Array.from(node.querySelectorAll<SVGRectElement>('.grid-cell'));
    let frame = 0;
    let next = 0;
    let last = '';
    let point: { x: number; y: number } | null = null;
    // One pending fade per cell: reusing a cell cancels its old timer, so an earlier fade cannot
    // switch off the newer highlight.
    const timers = new Map<SVGRectElement, number>();

    const paint = () => {
      frame = 0;
      if (!point) return;
      const box = node.getBoundingClientRect();
      const col = Math.floor((point.x - box.left) / CELL);
      const row = Math.floor((point.y - box.top) / CELL);
      const key = `${col}:${row}`;
      if (key === last || col < 0 || row < 0) return;
      last = key;
      const cell = cells[next];
      next = (next + 1) % cells.length;
      cell.setAttribute('x', String(col * CELL + 1));
      cell.setAttribute('y', String(row * CELL + 1));
      cell.setAttribute('data-on', '');
      window.clearTimeout(timers.get(cell));
      timers.set(
        cell,
        window.setTimeout(() => {
          cell.removeAttribute('data-on');
          timers.delete(cell);
        }, 140),
      );
    };

    const onMove = (event: PointerEvent) => {
      if (event.pointerType !== 'mouse') return;
      point = { x: event.clientX, y: event.clientY };
      if (!frame) frame = requestAnimationFrame(paint);
    };
    const onLeave = () => {
      point = null;
      last = '';
    };

    host.addEventListener('pointermove', onMove, { passive: true });
    host.addEventListener('pointerleave', onLeave);
    return () => {
      host.removeEventListener('pointermove', onMove);
      host.removeEventListener('pointerleave', onLeave);
      cancelAnimationFrame(frame);
      for (const timer of timers.values()) window.clearTimeout(timer);
    };
  }, []);

  return (
    <svg ref={svg} aria-hidden="true" focusable="false">
      <defs>
        <pattern id={`grid-${id}`} width={CELL} height={CELL} patternUnits="userSpaceOnUse">
          <path d={`M ${CELL} 0 L 0 0 0 ${CELL}`} fill="none" stroke="var(--grid-line)" strokeWidth="1" />
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill={`url(#grid-${id})`} />
      {Array.from({ length: TRAIL }, (_, index) => (
        <rect key={index} className="grid-cell" x={-CELL} y={-CELL} width={CELL - 1} height={CELL - 1} rx="3" />
      ))}
    </svg>
  );
}
