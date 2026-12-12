/**
 * The two browser navigations the Files tab makes with a signed link (S1-011 AC5), kept here so
 * tests can replace them (jsdom cannot navigate).
 */

/** Starts a download: the link's `Content-Disposition: attachment` keeps this page in place. */
export function startDownload(url: string): void {
  globalThis.location.assign(url);
}

/**
 * Opens an empty tab synchronously, inside the click, so popup blockers allow it; the caller
 * points it at the signed link once that arrives. The new tab gets no handle on this page.
 */
export function openBlankTab(): { show: (url: string) => void; close: () => void } | null {
  const tab = globalThis.open("", "_blank");
  if (!tab) return null;
  tab.opener = null;
  return {
    show: (url) => {
      tab.location.replace(url);
    },
    close: () => {
      tab.close();
    },
  };
}
