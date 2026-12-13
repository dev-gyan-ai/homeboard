import { formatDate } from "@/lib/dates";
import type { PhotoOut } from "./api";

/** "Today", "Yesterday" or "Jun 11, 2026" for a `YYYY-MM-DD` day in the organization's zone. */
export function dayHeading(day: string, today: string): string {
  if (day === today) return "Today";
  const yesterday = new Date(`${today}T00:00:00Z`);
  yesterday.setUTCDate(yesterday.getUTCDate() - 1);
  if (day === yesterday.toISOString().slice(0, 10)) return "Yesterday";
  return formatDate(day);
}

/** Today's date (`YYYY-MM-DD`) in `timeZone`, or in the browser's zone when it is unknown. */
export function todayIn(timeZone: string | undefined, now: Date = new Date()): string {
  try {
    return new Intl.DateTimeFormat("en-CA", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      ...(timeZone ? { timeZone } : {}),
    }).format(now);
  } catch {
    return now.toISOString().slice(0, 10);
  }
}

export type DayGroup = { day: string; photos: PhotoOut[] };

/** Consecutive photos with the same `group_date` (the server sends them newest day first). */
export function groupByDay(photos: readonly PhotoOut[]): DayGroup[] {
  const groups: DayGroup[] = [];
  for (const photo of photos) {
    const last = groups[groups.length - 1];
    if (last?.day === photo.group_date) last.photos.push(photo);
    else groups.push({ day: photo.group_date, photos: [photo] });
  }
  return groups;
}
