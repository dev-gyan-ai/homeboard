import { useEffect } from "react";
import { ErrorFallback } from "@/components/ErrorFallback";
import { reportError } from "@/lib/sentry";

export function RouteErrorFallback({ error }: { error: unknown }) {
  useEffect(() => {
    reportError(error);
  }, [error]);
  return <ErrorFallback />;
}
