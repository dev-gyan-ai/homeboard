import { expect, test, type Page } from "@playwright/test";

// S1-002 AC9: contacts work one-handed at 375 px with no sideways scroll.

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1002-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`Contacts Builders ${stamp}`);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible({
    timeout: 20_000,
  });
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

test("create, list and open a contact without sideways scroll", async ({ page }, testInfo) => {
  test.setTimeout(60_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  const company = `Long Named Plumbing and Mechanical Contractors ${stamp}`;
  await signUpAndCreateCompany(page, stamp);

  await page.goto("/contacts");
  // The first load of a route compiles it on the dev server, so allow extra time.
  await expect(page.getByText("No contacts yet")).toBeVisible({ timeout: 20_000 });
  await expectNoHorizontalScroll(page);

  await page.getByRole("link", { name: "Add your first contact" }).click();
  await expect(page.getByRole("heading", { name: "New contact", exact: true })).toBeVisible({
    timeout: 20_000,
  });
  await page.getByLabel("Subcontractor").check({ force: true });
  await page.getByRole("textbox", { name: "Name" }).fill("Pat Plumber");
  await page.getByRole("textbox", { name: "Company" }).fill(company);
  await page.getByRole("textbox", { name: "Trade" }).fill("Plumbing");
  await page.getByRole("textbox", { name: "Email" }).fill(`pat-${stamp}@example-plumbing-and-mechanical.com`);
  await page.getByRole("textbox", { name: "Phone" }).fill("(555) 010-2000");
  await page.getByRole("textbox", { name: "Address" }).fill("1234 A Very Long Street Name, Springfield, IL 62704");
  await expectNoHorizontalScroll(page);
  await page.getByRole("button", { name: "Save contact" }).click();

  await expect(page.getByRole("heading", { name: "Contacts", exact: true })).toBeVisible();
  const row = page.getByRole("link", { name: "Pat Plumber" }).locator("visible=true").first();
  await expect(row).toBeVisible();
  await expectNoHorizontalScroll(page);

  await row.click();
  await expect(page.getByRole("heading", { name: "Pat Plumber", exact: true })).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.getByRole("link", { name: "(555) 010-2000" })).toBeVisible();
  await expectNoHorizontalScroll(page);
});
