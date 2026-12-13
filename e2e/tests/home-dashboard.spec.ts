import { expect as baseExpect, test, type Page } from "@playwright/test";
import { resetPublicFormLimits } from "./rate-limits";

test.beforeEach(async () => {
  await resetPublicFormLimits();
});

// S1-014: a brand-new company sees the getting-started prompt and empty cards; after adding a
// lead the Leads card counts it and the prompt goes away (AC1, AC5, AC9); no sideways scroll
// at 375 px (AC8). Runs on the desktop and the mobile project.

const expect = baseExpect.configure({ timeout: 15_000 });

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1014-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`Home Builders ${stamp}`);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

test("new company sees getting started; a lead shows up on the Leads card", async ({
  page,
}, testInfo) => {
  test.setTimeout(120_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  const contactName = `Hana Home ${stamp}`;
  await signUpAndCreateCompany(page, stamp);

  const started = page.getByTestId("card-getting-started");
  await expect(started).toBeVisible();
  await expect(started.getByRole("link", { name: "Add a lead" })).toBeVisible();
  await expect(started.getByRole("link", { name: "Create a project" })).toBeVisible();
  await expect(started.getByRole("link", { name: "Upload plans" })).toBeVisible();
  await expect(page.getByTestId("card-follow-ups").getByText("No follow-ups due")).toBeVisible();
  await expect(page.getByTestId("card-leads").getByText("No new leads")).toBeVisible();
  await expect(page.getByTestId("card-active-jobs").getByText("No active jobs")).toBeVisible();
  for (const name of ["today-schedule", "overdue-items", "cash-due"]) {
    await expect(page.getByTestId(`card-${name}`).getByText("Available soon")).toBeVisible();
  }
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);

  await started.getByRole("link", { name: "Add a lead" }).click();
  await page.getByRole("combobox", { name: "Contact 1" }).fill(contactName);
  await page.getByRole("option", { name: `Create '${contactName}'` }).click();
  await page.getByRole("button", { name: "Save lead" }).click();
  await expect(page.getByRole("heading", { name: contactName, exact: true })).toBeVisible();

  await page.goto("/");
  const leads = page.getByTestId("card-leads");
  await expect(leads.getByText("New leads")).toBeVisible();
  await expect(leads.getByText("Open leads")).toBeVisible();
  await expect(page.getByTestId("card-getting-started")).toHaveCount(0);
  await leads.getByRole("link", { name: /New leads/ }).click();
  await expect(page).toHaveURL(/\/leads\?.*status/);
});
