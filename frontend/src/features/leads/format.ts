/**
 * Date display for leads. A calendar date ("2027-03-15") is shown as written, with no time zone
 * shift; a timestamp is shown in the organization's time zone.
 */

const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

/** "2027-03-15" -> "Mar 15, 2027". Anything else is returned unchanged. */
export function formatCalendarDate(value: string): string {
  const match = DATE_RE.exec(value);
  if (!match) return value;
  const [, y = "0", m = "1", d = "1"] = match;
  const date = new Date(Date.UTC(Number(y), Number(m) - 1, Number(d)));
  return new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" }).format(date);
}

/** An ISO timestamp as "Dec 12, 2026, 3:04 PM" in `timeZone` (the browser's when missing). */
export function formatTimestamp(value: string, timeZone?: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  try {
    return new Intl.DateTimeFormat("en-US", {
      dateStyle: "medium",
      timeStyle: "short",
      ...(timeZone ? { timeZone } : {}),
    }).format(date);
  } catch {
    // An unknown zone name: fall back to the browser's zone rather than failing the page.
    return new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short" }).format(
      date,
    );
  }
}
