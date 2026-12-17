/** Join class names, dropping falsy values. Deliberately tiny: no class-merging runtime ships. */
export function cn(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(' ');
}
