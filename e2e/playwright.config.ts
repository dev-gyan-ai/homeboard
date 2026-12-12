import { defineConfig, devices } from "@playwright/test";

// Chromium refuses to load plain-HTTP pages from the compose hostname "web" (it fails with
// ERR_SSL_PROTOCOL_ERROR). So the browser uses the alias "web-e2e" and resolves it to the real
// service host. Vite lists the alias in server.allowedHosts.
const serviceUrl = new URL(process.env["E2E_BASE_URL"] ?? "http://web:5173");
const browserUrl = new URL(serviceUrl);
const aliased = serviceUrl.hostname === "web";
if (aliased) browserUrl.hostname = "web-e2e";

export default defineConfig({
  testDir: "./tests",
  outputDir: "test-results",
  fullyParallel: true,
  forbidOnly: !!process.env["CI"],
  retries: process.env["CI"] ? 1 : 0,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  use: {
    baseURL: browserUrl.origin,
    trace: "retain-on-failure",
    launchOptions: {
      args: aliased ? [`--host-resolver-rules=MAP web-e2e ${serviceUrl.hostname}`] : [],
    },
  },
  projects: [
    { name: "desktop-chromium", use: { ...devices["Desktop Chrome"] } },
    {
      name: "mobile-chromium",
      use: { ...devices["Desktop Chrome"], viewport: { width: 375, height: 812 }, hasTouch: true },
    },
  ],
});
