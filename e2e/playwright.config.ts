import { defineConfig, devices } from "@playwright/test";

// The browser reaches the app through the compose network alias "web-e2e" (Chromium refuses
// plain-HTTP pages on the bare "web" hostname). Vite lists the alias in server.allowedHosts.
const baseURL = process.env["E2E_BASE_URL"] ?? "http://web-e2e:5173";

export default defineConfig({
  testDir: "./tests",
  outputDir: "test-results",
  fullyParallel: true,
  forbidOnly: !!process.env["CI"],
  retries: process.env["CI"] ? 1 : 0,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  use: {
    baseURL,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop-chromium", use: { ...devices["Desktop Chrome"] } },
    {
      name: "mobile-chromium",
      use: { ...devices["Desktop Chrome"], viewport: { width: 375, height: 812 }, hasTouch: true },
    },
  ],
});
