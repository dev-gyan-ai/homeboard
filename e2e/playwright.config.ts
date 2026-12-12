import { defineConfig, devices } from "@playwright/test";

// The browser reaches the app through the compose network alias "web-e2e" (Chromium refuses
// plain-HTTP pages on the bare "web" hostname). Vite lists the alias in server.allowedHosts.
const baseURL = process.env["E2E_BASE_URL"] ?? "http://web-e2e:5173";

// S1-011: presigned storage URLs are signed for the host the browser uses on the developer's
// machine (S3_PUBLIC_ENDPOINT_URL, e.g. localhost:9000). Inside the Playwright container that
// host is MinIO, so Chromium resolves it there; the URL and its signed Host header stay as is.
const storage = new URL(process.env["S3_PUBLIC_ENDPOINT_URL"] ?? "http://localhost:9000");
const storageHost = `${storage.hostname}:${storage.port || "80"}`;
const storageTarget = process.env["E2E_STORAGE_TARGET"] ?? "minio:9000";
const launchOptions = { args: [`--host-resolver-rules=MAP ${storageHost} ${storageTarget}`] };

export default defineConfig({
  testDir: "./tests",
  outputDir: "test-results",
  fullyParallel: true,
  forbidOnly: !!process.env["CI"],
  retries: process.env["CI"] ? 1 : 0,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  // The suite runs against the Vite dev server, which compiles each route on its first load.
  // With several workers hitting a cold server that can take longer than the default 5 s.
  expect: { timeout: 15_000 },
  use: {
    baseURL,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop-chromium", use: { ...devices["Desktop Chrome"], launchOptions } },
    {
      name: "mobile-chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 375, height: 812 },
        hasTouch: true,
        launchOptions,
      },
    },
  ],
});
