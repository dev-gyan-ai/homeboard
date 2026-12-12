import type { InfiniteData } from "@tanstack/react-query";

/** The backend's `CursorPage[T]` shape (`core/pagination.py`). */
export type CursorPageShape<T> = { items: T[]; next_cursor: string | null };

/**
 * Spread into `useInfiniteQuery({...})` for any `CursorPage` endpoint (S1-001): the first page
 * has no cursor, and the next one uses the page's `next_cursor` until it is null.
 */
export const cursorPageParams = {
  initialPageParam: undefined as string | undefined,
  getNextPageParam: (last: { next_cursor: string | null }): string | undefined =>
    last.next_cursor ?? undefined,
};

/** Every item of every loaded page, in order. */
export function flattenPages<T>(data: InfiniteData<CursorPageShape<T>> | undefined): T[] {
  return data ? data.pages.flatMap((page) => page.items) : [];
}
