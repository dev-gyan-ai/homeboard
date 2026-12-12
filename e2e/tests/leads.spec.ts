import { expect as baseExpect, test, type Page } from "@playwright/test";

// S1-003: create a lead with a new inline contact (AC1, AC3), find it with filters and search
// (AC4, AC12), open and edit it (AC6), move it to Lost with a reason (AC5), and every screen fits
// 375 px with no sideways scroll (AC11). Runs on the desktop and the mobile project.

// The first load of each screen compiles modules on the dev server (slow on an NTFS bind mount),
// so waits get more room than the 5 s default. Assertions are unchanged.
const expect = baseExpect.configure({ timeout: 15_000 });

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1003-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`Lead Builders ${stamp}`);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

/** Below `md` the filters sit behind a "Filters" toggle; open it if it's there. */
async function openFilters(page: Page) {
  const toggle = page.getByRole("button", { name: /^Filters/ });
  if ((await toggle.isVisible()) && (await toggle.getAttribute("aria-expanded")) === "false") {
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
  }
}

function visibleLink(page: Page, name: string) {
  return page.getByRole("link", { name, exact: true }).filter({ visible: true });
}

test("create, filter, open and edit a lead", async ({ page }, testInfo) => {
  test.setTimeout(90_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  const contactName = `Pat Prospect ${stamp}`;
  await signUpAndCreateCompany(page, stamp);

  // AC12: an empty list prompts for the first lead.
  await page.goto("/leads");
  await expect(page.getByRole("heading", { name: "Leads", exact: true })).toBeVisible();
  await expect(page.getByText("No leads yet")).toBeVisible();
  await expectNoHorizontalScroll(page);
  await page.getByRole("link", { name: "Add your first lead" }).click();

  // AC1: a new contact created inline with a name; the title defaults to it.
  await expect(page.getByRole("heading", { name: "New lead", exact: true })).toBeVisible();
  await page.getByRole("combobox", { name: "Contact 1" }).fill(contactName);
  await page.getByRole("option", { name: `Create '${contactName}'` }).click();
  await page.getByLabel("Contact 1 email (optional)").fill(`pat-${Date.now()}@example.com`);
  await page.getByLabel("Address").fill("12 Oak Street");
  await page.getByRole("combobox", { name: "Source" }).selectOption("referral");
  await page.getByRole("combobox", { name: "Project type" }).selectOption("kitchen");
  await page.getByLabel("Estimated value ($)").fill("25000.5");
  await page.getByLabel("Confidence (%)").fill("60");
  await expect(page.getByRole("combobox", { name: "Salesperson" })).not.toHaveValue("");
  await expectNoHorizontalScroll(page);
  await page.getByRole("button", { name: "Save lead" }).click();

  // The detail page: status New, money with 2 decimals (AC3).
  await expect(page.getByRole("heading", { name: contactName, exact: true })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Status" })).toHaveValue("new");
  await expect(page.getByText("$25,000.50")).toBeVisible();
  await expect(page.getByText(/^Updated by E2E Owner,/)).toBeVisible();
  await expectNoHorizontalScroll(page);

  // AC4: the list shows it with the open pipeline total.
  await page.getByRole("link", { name: "Back to leads" }).click();
  await expect(visibleLink(page, contactName)).toBeVisible();
  await expect(page.getByText("Open pipeline: $25,000.50")).toBeVisible();
  await expectNoHorizontalScroll(page);

  // Filters: a project type with no match, then Clear filters (AC12).
  await openFilters(page);
  await page.getByRole("combobox", { name: "Project type" }).selectOption("bath");
  await expect(page.getByText("No leads match these filters")).toBeVisible();
  await expect(page).toHaveURL(/projectType=bath/);
  await page.getByRole("button", { name: "Clear filters" }).first().click();
  await expect(visibleLink(page, contactName)).toBeVisible();

  // Status and source filters plus a search on the address.
  await openFilters(page);
  await page.getByRole("checkbox", { name: "New" }).click();
  await page.getByRole("combobox", { name: "Source" }).selectOption("referral");
  await page.getByRole("searchbox", { name: "Search leads" }).fill("oak street");
  await expect(page).toHaveURL(/q=oak/);
  await expect(visibleLink(page, contactName)).toBeVisible();
  await page.getByRole("checkbox", { name: "Won" }).click();
  await page.getByRole("checkbox", { name: "New" }).click();
  await expect(page.getByText("No leads match these filters")).toBeVisible();
  await expectNoHorizontalScroll(page);
  await page.getByRole("button", { name: "Clear filters" }).first().click();

  // AC6: open and edit.
  await visibleLink(page, contactName).click();
  await expect(page.getByRole("heading", { name: contactName, exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Edit", exact: true }).click();
  await expect(page.getByLabel("Title")).toHaveValue(contactName);
  await expectNoHorizontalScroll(page);
  await page.getByLabel("Title").fill(`Kitchen for ${stamp}`);
  await page.getByLabel("Confidence (%)").fill("80");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(
    page.getByRole("heading", { name: `Kitchen for ${stamp}`, exact: true }),
  ).toBeVisible();
  await expect(page.getByText("80%")).toBeVisible();

  // AC5: Lost with an optional reason.
  await page.getByRole("combobox", { name: "Status" }).selectOption("lost");
  const dialog = page.getByRole("dialog", { name: "Mark this lead as lost?" });
  await dialog.getByLabel("Lost reason (optional)").fill("Chose another builder");
  await dialog.getByRole("button", { name: "Mark as lost" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Chose another builder")).toBeVisible();

  // Lost leads leave the open pipeline.
  await page.getByRole("link", { name: "Back to leads" }).click();
  await expect(visibleLink(page, `Kitchen for ${stamp}`)).toBeVisible();
  await expect(page.getByText("Open pipeline: $0.00")).toBeVisible();
  await expectNoHorizontalScroll(page);
});
