import { useCallback, useSyncExternalStore } from "react";

/** Tailwind's `md` breakpoint: tables from here up, cards below (mobile first). */
export const DESKTOP_QUERY = "(min-width: 768px)";

function hasMatchMedia(): boolean {
  return typeof globalThis.matchMedia === "function";
}

/**
 * Whether the media query matches, kept in sync with the window. Without `matchMedia` (old
 * browsers, tests) it reports false, so the mobile layout is the fallback.
 */
export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (onChange: () => void) => {
      if (!hasMatchMedia()) return () => undefined;
      const list = globalThis.matchMedia(query);
      list.addEventListener("change", onChange);
      return () => {
        list.removeEventListener("change", onChange);
      };
    },
    [query],
  );
  const getSnapshot = () => (hasMatchMedia() ? globalThis.matchMedia(query).matches : false);
  return useSyncExternalStore(subscribe, getSnapshot, () => false);
}
