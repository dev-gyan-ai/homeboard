import type { ReactNode } from "react";

export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-dvh items-center justify-center px-4 py-8">
      <div className="w-full max-w-sm">
        <p className="mb-4 text-center text-lg font-semibold">HomeBoard</p>
        {children}
      </div>
    </main>
  );
}
