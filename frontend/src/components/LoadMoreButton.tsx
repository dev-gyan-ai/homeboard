import { Button } from "@/components/ui/button";

/**
 * "Load more" for a `useInfiniteQuery` list over a `CursorPage` (S1-001). Renders nothing when
 * there is no next page.
 */
export function LoadMoreButton({
  hasNextPage,
  isFetchingNextPage,
  onLoadMore,
  label = "Load more",
}: {
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  onLoadMore: () => void;
  label?: string;
}) {
  if (!hasNextPage) return null;
  return (
    <Button
      type="button"
      variant="outline"
      className="w-full sm:w-auto sm:self-center"
      onClick={onLoadMore}
      disabled={isFetchingNextPage}
      aria-busy={isFetchingNextPage}
    >
      {isFetchingNextPage ? "Loading…" : label}
    </Button>
  );
}
