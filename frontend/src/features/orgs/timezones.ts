/** Organization time zones (S1-001 AC10, AC11). The server is the authority on valid names. */

export const DEFAULT_ORG_TIMEZONE = "America/New_York";

/** The backend's message for `timezone_invalid` (`orgs/schemas.py`). */
export const TIMEZONE_INVALID_MESSAGE = "Choose a time zone from the list.";

/** The browser's IANA zone (for example "America/Chicago"), or undefined if it can't be read. */
export function browserTimeZone(): string | undefined {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return typeof zone === "string" && zone.length > 0 ? zone : undefined;
  } catch {
    return undefined;
  }
}

let cachedZones: readonly string[] | undefined;

/**
 * Every IANA zone the browser knows (canonical names, sorted). "UTC" is added because some
 * engines leave it out. Falls back to the default zone if the browser has no list.
 */
export function supportedTimeZones(): readonly string[] {
  if (cachedZones) return cachedZones;
  let zones: string[] = [];
  try {
    zones = Intl.supportedValuesOf("timeZone");
  } catch {
    zones = [];
  }
  const all = new Set([...zones, "UTC", DEFAULT_ORG_TIMEZONE]);
  cachedZones = [...all].sort((a, b) => a.localeCompare(b, "en"));
  return cachedZones;
}

/** "America/Argentina/Buenos_Aires" -> "America / Argentina / Buenos Aires". */
export function timeZoneLabel(zone: string): string {
  return zone.replaceAll("_", " ").replaceAll("/", " / ");
}

/** The zone's current UTC offset, for example "GMT-6", or "" if the browser can't say. */
export function timeZoneOffset(zone: string, at: Date = new Date()): string {
  try {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: zone,
      timeZoneName: "shortOffset",
    }).formatToParts(at);
    return parts.find((part) => part.type === "timeZoneName")?.value ?? "";
  } catch {
    return "";
  }
}

function normalize(text: string): string {
  return text
    .toLowerCase()
    .replaceAll(/[\s_/]+/g, " ")
    .trim();
}

/**
 * Zones whose name contains every word of `query` (case-insensitive; spaces, underscores and
 * slashes are the same). An empty query returns every zone.
 */
export function filterTimeZones(zones: readonly string[], query: string): readonly string[] {
  const words = normalize(query).split(" ").filter(Boolean);
  if (words.length === 0) return zones;
  return zones.filter((zone) => {
    const name = normalize(zone);
    return words.every((word) => name.includes(word));
  });
}
