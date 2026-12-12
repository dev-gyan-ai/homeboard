/**
 * Which user this device is signed in as, so an account switch is noticed even when the page that
 * signs in has not loaded `me` (the magic-link page) and so other tabs can be told.
 *
 * - `localStorage["bm.userId"]` holds the user ID (a selector, not a secret).
 * - The tab remembers the ID it last saw in memory; when another tab changes the stored ID, this
 *   tab reloads (mirrors `installActiveOrgSync`).
 */
export const SIGNED_IN_USER_KEY = "bm.userId";

let tabUserId: string | null = null;

export function getStoredUserId(): string | null {
  try {
    return globalThis.localStorage.getItem(SIGNED_IN_USER_KEY);
  } catch {
    return null; // Storage blocked: only the cross-tab check is lost.
  }
}

/** Records the signed-in user (or null on sign-out) for this tab and this device. */
export function setSignedInUserId(id: string | null): void {
  tabUserId = id;
  try {
    if (id) globalThis.localStorage.setItem(SIGNED_IN_USER_KEY, id);
    else globalThis.localStorage.removeItem(SIGNED_IN_USER_KEY);
  } catch {
    // Storage blocked or full: this tab still works.
  }
}

/** Reloads this tab when another tab signs in as someone else or signs out. */
export function installSignedInUserSync(
  reload: () => void = () => {
    globalThis.location.reload();
  },
): () => void {
  const onStorage = (event: StorageEvent) => {
    if (event.key !== SIGNED_IN_USER_KEY) return;
    if (tabUserId === null || event.newValue === tabUserId) return;
    reload();
  };
  globalThis.addEventListener("storage", onStorage);
  return () => {
    globalThis.removeEventListener("storage", onStorage);
  };
}
