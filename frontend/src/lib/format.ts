const UNITS = ["KB", "MB", "GB", "TB"] as const;

/**
 * A byte count for people (S1-011): "0 B", "512 B", "1.5 KB", "3 MB", "100 MB". Binary units
 * (1 KB = 1024 B), so the 100 MB upload limit reads as "100 MB". One decimal below 10, none above.
 */
export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1024) return `${String(Math.round(bytes))} B`;
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const rounded = value < 10 ? Math.round(value * 10) / 10 : Math.round(value);
  // 1023.6 KB rounds to 1024 KB: show the next unit instead.
  if (rounded >= 1024 && unit < UNITS.length - 1) return `1 ${UNITS[unit + 1] ?? ""}`;
  return `${String(rounded)} ${UNITS[unit] ?? ""}`;
}

/** A date and time in the organization's zone, e.g. "Dec 12, 2026, 3:04 PM"; "" if invalid. */
export function formatDateTime(iso: string, timeZone?: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
      ...(timeZone ? { timeZone } : {}),
    }).format(date);
  } catch {
    // An unknown zone name: fall back to the browser's zone rather than showing nothing.
    return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(
      date,
    );
  }
}
