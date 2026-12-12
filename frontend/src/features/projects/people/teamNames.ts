const MAX_TEAM_NAMES = 3;

/** "Ada, Bo, Cy +2": at most three names, then how many more (S1-009 AC9). */
export function teamNamesText(names: readonly string[]): string {
  const shown = names.slice(0, MAX_TEAM_NAMES).join(", ");
  const extra = names.length - MAX_TEAM_NAMES;
  return extra > 0 ? `${shown} +${String(extra)}` : shown;
}
