import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, expect, vi } from "vitest";
import { setSignedInUserId } from "@/features/auth/signedInUser";
import { setActiveOrgId } from "@/features/orgs/activeOrg";
import { consoleIssues } from "./console";

// The global loading bar shows after a 200 ms timer; in other tests that state update would
// land outside act() and trip the console check below. Its own test unmocks it (S2-015).
vi.mock("@/components/GlobalLoadingBar", () => ({ GlobalLoadingBar: () => null }));

// jsdom does not implement scrollTo; the router calls it on navigation.
window.scrollTo = () => undefined;

beforeEach(() => {
  consoleIssues.length = 0;
  vi.spyOn(console, "error").mockImplementation((...args: unknown[]) => consoleIssues.push(args));
  vi.spyOn(console, "warn").mockImplementation((...args: unknown[]) => consoleIssues.push(args));
});

afterEach(() => {
  cleanup();
  document.cookie = "csrf_token=; max-age=0; path=/";
  document.cookie = "__Host-csrf_token=; max-age=0; path=/; secure";
  setActiveOrgId(null);
  setSignedInUserId(null);
  globalThis.localStorage.clear();
  globalThis.history.replaceState(null, "", "/");
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  expect(consoleIssues, "console.error/warn was called").toEqual([]);
});
