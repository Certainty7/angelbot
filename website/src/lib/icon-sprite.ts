import type { LucideIcon } from 'lucide-react';

/** Fragment id of an icon inside <IconSprite>. Lucide sets `displayName` on every icon. */
export function iconId(icon: LucideIcon): string {
  if (!icon.displayName) throw new Error('Lucide icon without a displayName cannot join the sprite');
  return `i-${icon.displayName}`;
}
