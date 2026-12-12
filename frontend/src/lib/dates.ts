const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

const formatter = new Intl.DateTimeFormat("en-US", {
  year: "numeric",
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});

/**
 * A calendar date from the API ("2027-03-01") as "Mar 1, 2027". Formatted in UTC so the day
 * never shifts with the browser's time zone. Anything else is returned unchanged.
 */
export function formatDate(value: string): string {
  const match = DATE_RE.exec(value);
  if (!match) return value;
  const [, year, month, day] = match;
  return formatter.format(new Date(Date.UTC(Number(year), Number(month) - 1, Number(day))));
}
