import {
  Brain,
  Film,
  Gavel,
  ListChecks,
  MessagesSquare,
  MousePointerClick,
  Music,
  ServerCog,
  Settings2,
  SlidersHorizontal,
  Users,
  type LucideIcon,
} from 'lucide-react';

/** One icon per catalogue category. Unknown categories fall back to a neutral icon, so a new
 *  category from generate.py never breaks the build. */
const ICONS: Record<string, LucideIcon> = {
  admin: Gavel,
  ai_chat: MessagesSquare,
  community: Users,
  context_menus: MousePointerClick,
  control: SlidersHorizontal,
  flagship: ServerCog,
  media_tools: Film,
  memory_rules: Brain,
  music: Music,
  setup_and_catchup: Settings2,
};

export function categoryIcon(category: string): LucideIcon {
  // Own keys only: `constructor` or `toString` must not resolve to Object.prototype members.
  return Object.hasOwn(ICONS, category) ? ICONS[category] : ListChecks;
}
