/** The address shape the API returns (all parts optional). */
export type MapsAddress = {
  street?: string | null;
  city?: string | null;
  state?: string | null;
  postal_code?: string | null;
};

/** "12 Oak St, Springfield, IL 62701"; empty string when no part is set. */
export function addressOneLine(address: MapsAddress): string {
  const part = (value: string | null | undefined) => value?.trim() ?? "";
  const stateZip = [part(address.state), part(address.postal_code)].filter(Boolean).join(" ");
  return [part(address.street), part(address.city), stateZip].filter(Boolean).join(", ");
}

/**
 * A map-search link for the address (S1-008 AC5): Google's universal URL, which opens the map
 * app on phones. Null when the address is empty. No geocoding and no embedded map.
 */
export function mapsUrl(address: MapsAddress): string | null {
  const line = addressOneLine(address);
  if (!line) return null;
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(line)}`;
}
