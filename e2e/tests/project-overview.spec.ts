import { expect, test, type Page } from "@playwright/test";

// S1-010: the job dashboard. A new project shows its status, "No dates set", the contract card
// (the owner holds financials.view), the Files link and the "Available soon" slots; changing the
// status from the header shows at once.

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1010-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`S1-010 Builders ${stamp}`);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

test("the job dashboard shows facts, cards and a status change", async ({ page }, testInfo) => {
  test.setTimeout(90_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  await signUpAndCreateCompany(page, stamp);

  const projectName = `Dashboard job ${stamp}`;
  await page.goto("/projects");
  await page.getByRole("button", { name: "New project" }).click();
  const create = page.getByRole("dialog", { name: "New project" });
  await create.getByLabel("Project name").fill(projectName);
  await create.getByLabel("Street").fill("12 Oak St");
  await create.getByLabel("City").fill("Springfield");
  await create.getByRole("button", { name: "Create project" }).click();
  await expect(create).toBeHidden();
  await page.getByRole("main").getByRole("link", { name: projectName }).click();
  await expect(page).toHaveURL(/\/projects\/[0-9a-f-]{36}$/, { timeout: 15_000 });

  const dashboard = page.getByRole("region", { name: "Job dashboard" });
  await expect(dashboard).toBeVisible({ timeout: 15_000 });
  await expect(dashboard.getByText("No dates set")).toBeVisible();
  await expect(dashboard.getByText("No client assigned")).toBeVisible();
  await expect(dashboard.getByRole("link", { name: /Open in maps/ })).toBeVisible();
  await expect(dashboard.getByRole("heading", { name: "Contract" })).toBeVisible();
  for (const title of ["Schedule", "Tasks", "Daily logs and photos", "Change orders", "Invoices", "Budget"]) {
    await expect(dashboard.getByRole("heading", { name: title })).toBeVisible();
  }
  await expect(dashboard.getByText("Available soon")).toHaveCount(6);

  await dashboard.getByRole("combobox", { name: "Status" }).selectOption("In progress");
  await expect(dashboard.getByRole("combobox", { name: "Status" })).toHaveValue("in_progress");

  await dashboard.getByRole("link", { name: "Open project files" }).click();
  await expect(page).toHaveURL(/\/projects\/[0-9a-f-]{36}\/files$/);
});
