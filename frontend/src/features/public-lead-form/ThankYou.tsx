import { useEffect, useRef } from "react";

/** Shown after a successful (or duplicate, or honeypot) submission; focused so it is announced. */
export function ThankYou({ message }: { message: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.focus();
  }, []);
  return (
    <div
      ref={ref}
      role="status"
      tabIndex={-1}
      className="flex flex-col gap-2 rounded-lg border bg-card px-4 py-8 text-center outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      <p className="text-xl font-semibold">{message}</p>
      <p className="text-muted-foreground">We received your details.</p>
    </div>
  );
}
