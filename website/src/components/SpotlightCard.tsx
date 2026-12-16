import type { ReactNode } from 'react';

/*
 * Static card wrapper kept for components that still import it.
 * The pointer-tracking spotlight glow was removed in the Neo-Brutalist redesign:
 * no state, no effects, no CSS custom properties and no glow layers.
 */

type Props = { children?: ReactNode; className?: string };

export default function SpotlightCard({ children, className }: Props) {
  return <div className={className ? `spot-card ${className}` : 'spot-card'}>{children}</div>;
}
