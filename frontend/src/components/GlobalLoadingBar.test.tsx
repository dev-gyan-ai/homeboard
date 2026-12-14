import { QueryClient, QueryClientProvider, useMutation, useQuery } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GlobalLoadingBar, LOADING_BAR_DELAY_MS } from "./GlobalLoadingBar";

// src/test/setup.ts replaces the bar with a no-op for every other test file.
vi.unmock("./GlobalLoadingBar");

const routerState = vi.hoisted(() => ({ status: "idle", isLoading: false }));

vi.mock("@tanstack/react-router", () => ({
  useRouterState: ({ select }: { select: (s: typeof routerState) => unknown }) =>
    select(routerState),
}));

let resolveQuery: () => void = () => undefined;
let resolveMutation: () => void = () => undefined;

function Probe({ query, mutate }: { query?: boolean; mutate?: boolean }) {
  useQuery({
    queryKey: ["slow"],
    enabled: Boolean(query),
    queryFn: () =>
      new Promise<string>((r) => {
        resolveQuery = () => {
          r("ok");
        };
      }),
  });
  const m = useMutation({
    mutationFn: () =>
      new Promise<string>((r) => {
        resolveMutation = () => {
          r("ok");
        };
      }),
  });
  return (
    <button
      onClick={() => {
        m.mutate();
      }}
    >
      {mutate ? "go" : "idle"}
    </button>
  );
}

function setup(props: { query?: boolean } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = (p: { query?: boolean }) => (
    <QueryClientProvider client={client}>
      <GlobalLoadingBar />
      <Probe {...p} />
    </QueryClientProvider>
  );
  const result = render(view(props));
  return {
    ...result,
    rerenderWith: (p: { query?: boolean }) => {
      result.rerender(view(p));
    },
  };
}

const advance = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });

describe("GlobalLoadingBar", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    routerState.status = "idle";
    routerState.isLoading = false;
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("stays hidden when idle", async () => {
    setup();
    await advance(1000);
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("does not show when busy for less than the delay (AC1)", async () => {
    const { rerenderWith } = setup();
    rerenderWith({ query: true });
    await advance(LOADING_BAR_DELAY_MS - 50);
    expect(screen.queryByRole("progressbar")).toBeNull();
    act(() => {
      resolveQuery();
    });
    await advance(1000);
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("shows after the delay while a query is in flight, then hides when idle (AC2, AC3)", async () => {
    const { rerenderWith } = setup();
    rerenderWith({ query: true });
    await advance(LOADING_BAR_DELAY_MS + 10);
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
    act(() => {
      resolveQuery();
    });
    await advance(10);
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("shows while a mutation is in flight and hides when it settles (AC2, AC3)", async () => {
    setup();
    act(() => {
      screen.getByRole("button").click();
    });
    await advance(LOADING_BAR_DELAY_MS + 10);
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
    act(() => {
      resolveMutation();
    });
    await advance(10);
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("shows while a route is pending and hides when navigation finishes (AC2, AC3)", async () => {
    routerState.status = "pending";
    const { rerender } = setup();
    await advance(LOADING_BAR_DELAY_MS + 10);
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
    routerState.status = "idle";
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <GlobalLoadingBar />
      </QueryClientProvider>,
    );
    await advance(10);
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("has an accessible name and a polite live region (AC4)", async () => {
    routerState.isLoading = true;
    setup();
    await advance(LOADING_BAR_DELAY_MS + 10);
    expect(screen.getByRole("progressbar", { name: "Loading" })).toBeInTheDocument();
    const live = screen.getByText("Loading…");
    expect(live).toHaveAttribute("aria-live", "polite");
    expect(live).toHaveClass("sr-only");
  });

  it("is non-animated under reduced motion and does not block clicks or layout (AC5, AC6)", async () => {
    routerState.status = "pending";
    setup();
    await advance(LOADING_BAR_DELAY_MS + 10);
    const bar = screen.getByRole("progressbar");
    expect(bar).toHaveClass("motion-safe:animate-loading-bar", "motion-reduce:animate-none");
    expect(bar.parentElement).toHaveClass("fixed", "pointer-events-none", "top-0");
  });
});
