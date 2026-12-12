/**
 * A v4 UUID for one page load: the server creates one lead per id, so a double click or a retry
 * is harmless. `crypto.randomUUID` needs a secure context (https or localhost); the page can run
 * without one (e.g. `http://web:5173` in Playwright), so fall back to `getRandomValues`.
 */
export function newSubmissionId(): string {
  if (typeof globalThis.crypto.randomUUID === "function") return globalThis.crypto.randomUUID();
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40; // version 4
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80; // RFC 4122 variant
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
