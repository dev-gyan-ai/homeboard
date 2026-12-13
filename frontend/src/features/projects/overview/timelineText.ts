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
      // `days_until_start` is always set for this state; null would mean nothing to say.
      return timeline.days_until_start === null
        ? null
        : `Starts in ${plural(timeline.days_until_start, "day")}`;
    case "in_progress":
      if (timeline.days_remaining === null) return "In progress";
      if (timeline.days_remaining === 0) return "Due today";
      return `${plural(timeline.days_remaining, "day")} remaining`;
  }
}
