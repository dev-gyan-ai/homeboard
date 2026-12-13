import type { FileOut } from "../types";

/** How often lists refetch while a thumbnail is still being made (S1-013 AC1). */
export const PENDING_REFETCH_MS = 5000;

/** `refetchInterval` for a files or photos query: poll while any loaded file is pending. */
export function pollWhilePending(
  data: { pages: readonly { items: readonly FileOut[] }[] } | undefined,
): number | false {
  const pending = data?.pages.some((page) =>
    page.items.some((file) => file.media.status === "pending"),
  );
  return pending ? PENDING_REFETCH_MS : false;
}
