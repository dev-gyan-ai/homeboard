import { useCallback, useSyncExternalStore } from "react";

/** Tailwind's `md` breakpoint: tables and drag and drop from here up, cards below (mobile first). */
export const DESKTOP_QUERY = "(min-width: 768px)";
/** A touch screen as the main pointer: offer the camera and photo library. */
export const TOUCH_QUERY = "(pointer: coarse)";

function hasMatchMedia(): boolean {
  return typeof globalThis.matchMedia === "function";
}

/**
 * Whether the media query matches, kept in sync with the window. Without `matchMedia` (old
 * browsers) it reports false, so the mobile layout is the fallback. (jsdom has it and treats
 * its window as 1024 px wide: tests stub it for a phone.)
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
