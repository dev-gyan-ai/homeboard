import { expect, test } from "@playwright/test";

test("sign up, create a company and land on the dashboard", async ({ page }, testInfo) => {
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  const email = `e2e+${stamp}@example.com`;
  const company = `E2E Builders ${stamp}`;

  await page.goto("/sign-up");
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page.getByRole("heading", { name: "Create your company" })).toBeVisible();
  await page.getByLabel("Company name").fill(company);
  await page.getByRole("button", { name: "Create company" }).click();

  await expect(page).toHaveURL(/^[^?#]*\/$/);
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
  // A single membership has no switcher button: the shell shows the company and role as text.
  await expect(page.getByText(company, { exact: true })).toBeVisible();
  await expect(page.getByText("Owner", { exact: true })).toBeVisible();
});
