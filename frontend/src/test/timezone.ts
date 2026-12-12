import { vi } from "vitest";

type BrowserZone = { zone: string } | { zone: undefined } | { fails: true };

/**
 * Makes the browser report a time zone: `{zone: "America/Chicago"}`, `{zone: undefined}` (an
 * engine with no zone data) or `{fails: true}` (Intl throws). Other resolvedOptions fields keep
 * their real values.
 */
export function stubBrowserTimeZone(behavior: BrowserZone) {
  const real = new Intl.DateTimeFormat().resolvedOptions();
  return vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockImplementation(() => {
    if ("fails" in behavior) throw new RangeError("no time zone");
    // The type says string, but engines without zone data report undefined at runtime.
    return { ...real, timeZone: behavior.zone as string };
  });
}
