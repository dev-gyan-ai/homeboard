import { useIsFetching, useIsMutating } from "@tanstack/react-query";
import { useRouterState } from "@tanstack/react-router";
import { useEffect, useState } from "react";

/** A busy state must last this long before the bar shows, so fast loads never flash. */
export const LOADING_BAR_DELAY_MS = 200;

/** Thin top-of-page progress bar shown while a route or any query/mutation is in flight. */
export function GlobalLoadingBar() {
  const routePending = useRouterState({
    select: (s) => s.status === "pending" || s.isLoading,
  });
  const fetching = useIsFetching();
  const mutating = useIsMutating();
  const busy = routePending || fetching + mutating > 0;

  const [shown, setShown] = useState(false);

  useEffect(() => {
    if (!busy) return;
    const timer = setTimeout(() => {
      setShown(true);
    }, LOADING_BAR_DELAY_MS);
    return () => {
      clearTimeout(timer);
      setShown(false);
    };
  }, [busy]);

  const visible = busy && shown;

  if (!visible) return null;

  return (
    <div className="pointer-events-none fixed inset-x-0 top-0 z-[100] h-[3px] overflow-hidden">
      <div
        role="progressbar"
        aria-label="Loading"
        data-testid="global-loading-bar"
        className="bg-primary h-full w-full motion-safe:w-2/5 motion-safe:animate-loading-bar motion-reduce:w-full motion-reduce:animate-none"
      />
      <span aria-live="polite" className="sr-only">
        Loading…
      </span>
    </div>
  );
}
