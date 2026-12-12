/** Same rule as the backend's safe_redirect: only a same-origin relative path survives. */
export function safeRedirect(value: string | null | undefined): string {
  if (!value || value.length > 2000) return "/";
  if (!value.startsWith("/") || value.startsWith("//")) return "/";
  // Backslashes and control characters can be rewritten by browsers into "//host".
  // eslint-disable-next-line no-control-regex
  if (/[\\\u0000-\u001f\u007f]/.test(value)) return "/";
  return value;
}
