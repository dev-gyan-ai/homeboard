import { expect as baseExpect, test, type Page } from "@playwright/test";
import { resetPublicFormLimits } from "./rate-limits";

test.beforeEach(async () => {
  await resetPublicFormLimits();
});

// S1-004: the lead pipeline board. A lead from the public form shows in New with the "New" marker
// until it is opened (AC5); a card moves with "Move to" and stays after a reload (AC3); at 375 px
// the board shows one column at a time with no sideways page scroll (AC10). Runs on the desktop
// and the mobile project.

const expect = baseExpect.configure({ timeout: 15_000 });

async function signUpAndCreateCompany(page: Page, stamp: string, company: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1004-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(company);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

/** The column for a stage; on a phone the stage selector picks which one is shown. */
async function column(page: Page, stage: string) {
  const selector = page.getByRole("group", { name: "Stage" });
  if (await selector.isVisible()) {
    await selector.getByRole("button", { name: new RegExp(`^${stage}`) }).click();
  }
  return page.getByRole("region", { name: stage, exact: true });
}

test("a website lead shows New on the board and a card moves and stays moved", async ({
  page,
  browser,
  baseURL,
}, testInfo) => {
  test.setTimeout(150_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  const company = `Board Builders ${stamp}`;
  const visitorName = `Vera Visitor ${stamp}`;
  const manualName = `Mo Manual ${stamp}`;
  await signUpAndCreateCompany(page, stamp, company);

  // A website lead through the public form.
  await page.goto("/leads/website-form");
  const link = await page.getByLabel("Form link").inputValue();
  const key = link.split("/f/")[1] ?? "";
  expect(key).not.toBe("");
  const context = await browser.newContext({
    ...(baseURL ? { baseURL } : {}),
    viewport: page.viewportSize() ?? { width: 1280, height: 720 },
  });
  const visitor = await context.newPage();
  await visitor.goto(`/f/${key}`);
  await visitor.getByLabel("Name (required)").fill(visitorName);
  await visitor.getByLabel("Email (required)").fill(`vera-${stamp}@example.com`);
  await visitor.getByRole("button", { name: "Send" }).click();
  await expect(visitor.getByRole("status")).toContainText("will be in touch");
  await context.close();

  // A lead typed in by hand.
  await page.goto("/leads/new");
  await page.getByRole("combobox", { name: "Contact 1" }).fill(manualName);
  await page.getByRole("option", { name: `Create '${manualName}'` }).click();
  await page.getByRole("button", { name: "Save lead" }).click();
  await expect(page.getByRole("heading", { name: manualName, exact: true })).toBeVisible();

  // AC1, AC5: both are in New; only the website lead carries the "New" marker.
  await page.goto("/leads/board");
  await expect(page.getByRole("heading", { name: "Leads", exact: true })).toBeVisible();
  const newColumn = await column(page, "New");
  const websiteCard = newColumn.getByRole("listitem").filter({ hasText: visitorName });
  const manualCard = newColumn.getByRole("listitem").filter({ hasText: manualName });
  await expect(websiteCard).toBeVisible();
  await expect(manualCard).toBeVisible();
  await expect(websiteCard.getByText("New", { exact: true })).toBeVisible();
  await expect(manualCard.getByText("New", { exact: true })).toHaveCount(0);
  await expectNoHorizontalScroll(page);

  // Opening the website lead clears the marker.
  await websiteCard.getByRole("link", { name: visitorName }).click();
  await expect(page.getByRole("heading", { name: visitorName, exact: true })).toBeVisible();
  await page.goto("/leads/board");
  const reopened = await column(page, "New");
  await expect(reopened.getByRole("listitem").filter({ hasText: visitorName })).toBeVisible();
  await expect(
    reopened.getByRole("listitem").filter({ hasText: visitorName }).getByText("New", { exact: true }),
  ).toHaveCount(0);

  // AC3: move the manual lead with "Move to"; it is still there after a reload.
  await reopened
    .getByRole("button", { name: `Move ${manualName} to another stage` })
    .click();
  const moved = page.waitForResponse(
    (r) => r.url().endsWith("/status") && r.request().method() === "POST",
  );
  await page.getByRole("menuitem", { name: "Move to Contacted" }).click();
  expect((await moved).ok()).toBe(true);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Leads", exact: true })).toBeVisible();
  const contacted = await column(page, "Contacted");
  await expect(contacted.getByRole("listitem").filter({ hasText: manualName })).toBeVisible();
  const backInNew = await column(page, "New");
  await expect(backInNew.getByRole("listitem").filter({ hasText: manualName })).toHaveCount(0);
  await expect(backInNew.getByRole("listitem").filter({ hasText: visitorName })).toBeVisible();
  await expectNoHorizontalScroll(page);
});
