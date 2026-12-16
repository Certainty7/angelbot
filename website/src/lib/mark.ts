/**
 * Geometry of the Angel mark on a 64-unit square, shared by the Astro `Mark` and the React preview
 * so the two can't drift. The standalone copies in src/assets/brand/ are separate files for the
 * rasteriser and the favicon. Colours come from CSS (`.mark__halo` uses `--halo`, the strokes use
 * currentColor), so each theme sets them in one place.
 */
export const MARK = {
  viewBox: '0 0 64 64',
  halo: { cx: 32, cy: 12.5, rx: 14.5, ry: 4.6, width: 3.4 },
  letter: { d: 'M14.5 54 32 23.5 49.5 54', width: 6.2 },
  bar: { d: 'M23.4 43.2h17.2', width: 5 },
} as const;
