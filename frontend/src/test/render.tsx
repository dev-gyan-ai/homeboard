import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render } from "@testing-library/react";
import { meQuery, type Me } from "@/features/auth/meQuery";
import { createAppRouter } from "@/router";

export function createTestQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
}

export const testMe: Me = {
  user: {
    id: "0198f0a0-0000-7000-8000-000000000001",
    email: "ada@example.com",
    name: "Ada Builder",
    email_verified: true,
    has_password: true,
  },
};

/** Renders the app at `path`. Signed in by default (the cache is seeded); pass `me: null` for anonymous. */
export function renderRoute(path: string, options: { me?: Me | null | "fetch" } = {}) {
  const queryClient = createTestQueryClient();
  const me = options.me === undefined ? testMe : options.me;
  if (me !== "fetch") queryClient.setQueryData(meQuery.queryKey, me);
  const router = createAppRouter(queryClient, createMemoryHistory({ initialEntries: [path] }));
  const result = render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { ...result, router, queryClient };
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}
