import type { ReactNode } from "react";

// data-area lets builder branding override --brand for the client portal later.
export function PortalShell({ children }: { children: ReactNode }) {
  return (
    <div data-area="portal" className="min-h-dvh">
      <header className="border-b px-4 py-3">
        <span className="font-semibold">Client portal</span>
      </header>
      <main className="mx-auto max-w-3xl min-w-0 px-4 py-6">{children}</main>
    </div>
  );
}
