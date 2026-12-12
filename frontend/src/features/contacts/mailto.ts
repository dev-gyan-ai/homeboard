/**
 * The address with each part percent-encoded, so a stored `a?cc=x@y.com` can't add mail
 * headers (S1-002 review A1). The `@` stays literal.
 */
export function mailtoHref(email: string): string {
  const at = email.lastIndexOf("@");
  if (at < 0) return `mailto:${encodeURIComponent(email)}`;
  return `mailto:${encodeURIComponent(email.slice(0, at))}@${encodeURIComponent(email.slice(at + 1))}`;
}
