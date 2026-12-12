import { expect, test, type Page } from "@playwright/test";

// S1-001: the browser's zone is stored at company creation (AC10), the Owner can change it
// (AC11), and every new screen fits 375 px with 44 px navigation targets (AC8).
test.use({ timezoneId: "America/Chicago" });

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1001-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`S1 Builders ${stamp}`);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

test("company time zone, navigation and placeholder screens", async ({ page }, testInfo) => {
  // A long flow: sign-up plus seven screens, each a first load on a cold dev server.
  test.setTimeout(60_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  await signUpAndCreateCompany(page, stamp);

  // AC10: the browser's zone (America/Chicago here) was stored at creation.
  await page.goto("/settings/company");
  const zone = page.getByRole("combobox", { name: "Time zone" });
  await expect(zone).toHaveValue("America/Chicago");
  await expectNoHorizontalScroll(page);

  // AC11: the Owner picks another zone through the search and saves it.
  await page.getByLabel("Search time zones").fill("denver");
  await zone.selectOption("America/Denver");
  await page.getByRole("button", { name: "Save time zone" }).click();
  await expect(page.getByText("Time zone saved.")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("combobox", { name: "Time zone" })).toHaveValue("America/Denver");

  // AC2, AC3, AC8: each placeholder screen renders and has no sideways scroll. Contacts (S1-002)
  // and the project screens (S1-008) are real now; contacts.spec.ts and projects.spec.ts cover
  // them, and here only the projects list must render.
  for (const [path, heading] of [
    ["/leads", "Leads"],
  ] as const) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
    await expect(page.getByText("Coming soon in this sprint")).toBeVisible();
    await expectNoHorizontalScroll(page);
  }
  await page.goto("/projects");
  await expect(page.getByRole("heading", { name: "Projects", exact: true })).toBeVisible();
  await expect(page.getByText("Create your first project")).toBeVisible();
  await expectNoHorizontalScroll(page);

  // AC8: on a phone the areas are in the menu sheet, each at least 44 px tall.
  const menu = page.getByRole("button", { name: "Open menu" });
  if (await menu.isVisible()) {
    await menu.click();
    const nav = page.getByRole("navigation", { name: "Mobile navigation" });
    for (const label of ["Dashboard", "Leads", "Contacts", "Projects", "Company"]) {
      const box = await nav.getByRole("link", { name: label, exact: true }).boundingBox();
      expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
    }
    await nav.getByRole("link", { name: "Leads", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Leads", exact: true })).toBeVisible();
    await expect(page.getByRole("dialog")).toBeHidden();
  }
});
