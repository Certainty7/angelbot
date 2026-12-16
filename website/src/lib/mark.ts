/**
 * Geometry of the Angel mark: a geometric "A" split into two mirrored legs with a rose dot in the
 * centre, shared by the Astro `Mark` and the React preview so the two can't drift. The standalone
 * copies in src/assets/brand/ are separate files for the rasteriser and the favicon.
 */
export const MARK = {
  viewBox: '-4 -4 104 104',
  leftLeg: 'M 45.20 8.00 L 48.00 8.00 L 33.00 88.00 L 8.00 88.00 Z',
  rightLeg: 'M 50.80 8.00 L 48.00 8.00 L 63.00 88.00 L 88.00 88.00 Z',
  dot: { cx: 48, cy: 50, r: 7.5 },
} as const;
