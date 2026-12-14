import { readFileSync } from "node:fs";
import { expect as baseExpect, type APIRequestContext, type Page } from "@playwright/test";

/** Waits get more room than the default: the dev server compiles each screen on first load. */
export const expect = baseExpect.configure({ timeout: 30_000 });

/** The same file S2-011's backend test asserts (mounted read-only into the Playwright container). */
const EXPECTED_TOTALS_PATH =
  process.env["EXPECTED_TOTALS_PATH"] ?? "/fixtures/packs/expected_totals.json";

export type ExpectedTotals = {
  cost_total: string;
  markup_total: string;
  price_subtotal: string;
  tax: string;
  grand_total: string;
  margin_pct: string;
  markup_pct: string;
};

export function expectedKitchenTotals(): ExpectedTotals {
  const all = JSON.parse(readFileSync(EXPECTED_TOTALS_PATH, "utf8")) as Record<
    string,
    ExpectedTotals
  >;
  const totals = all["template:kitchen-remodel"];
  if (!totals) throw new Error("expected_totals.json has no template:kitchen-remodel");
  return totals;
}

export type E2EUser = { user_id: string; email: string };
export type E2EOrg = {
  organization_id: string;
  users: { owner: E2EUser; project_manager: E2EUser; office: E2EUser; field: E2EUser };
  other_org_owner: E2EUser;
};

/** A fresh organization with an Owner, Project Manager, Office and Field user, and a second one. */
export async function createOrg(request: APIRequestContext): Promise<E2EOrg> {
  const response = await request.post("/api/v1/dev/e2e/organization", {
    headers: { "X-E2E-Fixture": "1" },
  });
  expect(response.ok(), `fixture endpoint answered ${String(response.status())}`).toBe(true);
  return (await response.json()) as E2EOrg;
}

/** Signs `page` in as a user through the dev-login shortcut and opens the dashboard. */
export async function signInAs(page: Page, user: E2EUser): Promise<void> {
  await page.request.get("/api/v1/auth/csrf");
  const cookies = await page.context().cookies();
  const csrf = cookies.find((c) => c.name === "csrf_token")?.value ?? "";
  const response = await page.request.post("/api/v1/auth/dev-login", {
    data: { user_id: user.user_id },
    headers: { "X-CSRF-Token": csrf },
  });
  expect(response.ok(), `dev-login answered ${String(response.status())}`).toBe(true);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

/** Creates a lead with a new inline contact through the Leads screens; ends on its detail page. */
export async function createLead(page: Page, contactName: string): Promise<void> {
  await page.goto("/leads/new");
  await expect(page.getByRole("heading", { name: "New lead", exact: true })).toBeVisible();
  await page.getByRole("combobox", { name: "Contact 1" }).fill(contactName);
  await page.getByRole("option", { name: `Create '${contactName}'` }).click();
  await page.getByLabel("Contact 1 email (optional)").fill(`lead-${Date.now()}@example.com`);
  await page.getByLabel("Address").fill("12 Oak Street");
  await page.getByRole("combobox", { name: "Source" }).selectOption("referral");
  await page.getByRole("combobox", { name: "Project type" }).selectOption("kitchen");
  await page.getByRole("button", { name: "Save lead" }).click();
  await expect(page.getByRole("heading", { name: contactName, exact: true })).toBeVisible();
}

export async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, "the page scrolls sideways").toBeLessThanOrEqual(0);
}

const organizations = new WeakMap<Page, string>();

/** Remembers the organization id the app sends on its own requests (call before signing up). */
export function trackOrganization(page: Page): void {
  page.on("request", (request) => {
    const id = request.headers()["x-organization-id"];
    if (id) organizations.set(page, id);
  });
}

/** The headers a direct API read needs: the page's session cookies are shared, this adds the org. */
export function organizationHeaders(page: Page): Record<string, string> {
  const id = organizations.get(page);
  if (!id) throw new Error("No organization id seen yet; call trackOrganization(page) first");
  return { "X-Organization-Id": id };
}
