import { setRequestOrganization } from "@/api/client";

/**
 * The active organization.
 *
 * - This tab's choice lives in memory and drives the `X-Organization-Id` header, so a switch in
 *   another tab can never send this tab's writes to a different company.
 * - `localStorage["bm.activeOrgId"]` remembers the choice on this device for the next visit; the
 *   server remembers it too (`POST /organizations/{id}/activate`).
 * - When another tab switches, this tab reloads (see `installActiveOrgSync`).
 *
 * The ID is only a selector, not a secret: the server checks the membership on every request.
 */
export const ACTIVE_ORG_KEY = "bm.activeOrgId";

let tabOrgId: string | null = null;

function readStored(): string | null {
  try {
    return globalThis.localStorage.getItem(ACTIVE_ORG_KEY);
  } catch {
    return null; // Storage blocked: only the device memory is lost.
  }
}

/** This tab's organization, else the one remembered on this device. */
export function getActiveOrgId(): string | null {
  return tabOrgId ?? readStored();
}

export function setActiveOrgId(id: string | null): void {
  tabOrgId = id;
  setRequestOrganization(id);
  try {
    if (id) globalThis.localStorage.setItem(ACTIVE_ORG_KEY, id);
    else globalThis.localStorage.removeItem(ACTIVE_ORG_KEY);
  } catch {
    // Storage blocked or full: the tab still works; the server remembers via activate.
  }
}

/**
 * Reloads this tab when another tab switches organization (or signs out), so no screen keeps
 * showing one company while the device now remembers another. Returns an uninstaller.
 */
export function installActiveOrgSync(
  reload: () => void = () => {
    globalThis.location.reload();
  },
): () => void {
  const onStorage = (event: StorageEvent) => {
    if (event.key !== ACTIVE_ORG_KEY) return;
    if (tabOrgId === null || event.newValue === tabOrgId) return;
    reload();
  };
  globalThis.addEventListener("storage", onStorage);
  return () => {
    globalThis.removeEventListener("storage", onStorage);
  };
}
