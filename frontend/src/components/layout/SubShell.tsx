import type { ReactNode } from "react";

export function SubShell({ children }: { children: ReactNode }) {
  return (
    <div data-area="sub" className="min-h-dvh">
      <header className="border-b px-4 py-3">
        <span className="font-semibold">Subcontractor portal</span>
      </header>
      <main className="mx-auto max-w-3xl min-w-0 px-4 py-6">{children}</main>
    </div>
  );
}
