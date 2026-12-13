import type { ProjectTimeline } from "./api";

function plural(count: number, unit: string): string {
  return `${count} ${unit}${count === 1 ? "" : "s"}`;
}

/** The words for the timeline state (AC3, AC10); `null` for a closed project (nothing to count). */
export function timelineText(timeline: ProjectTimeline): string | null {
  switch (timeline.state) {
    case "closed":
      return null;
    case "no_dates":
      return "No dates set";
    case "overdue":
      return `Overdue by ${plural(timeline.overdue_days ?? 0, "day")}`;
    case "not_started":
      if (timeline.days_until_start !== null) {
        return `Starts in ${plural(timeline.days_until_start, "day")}`;
      }
      return "No dates set";
    case "in_progress":
      if (timeline.days_remaining === null) return "In progress";
      if (timeline.days_remaining === 0) return "Due today";
      return `${plural(timeline.days_remaining, "day")} remaining`;
  }
}
