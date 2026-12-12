import { expect as baseExpect, test, type Page } from "@playwright/test";

// S1-005: log activity on a lead (AC1, AC12), set a follow-up and find it in "Follow-ups due"
// (AC4, AC5), mark it done (timeline entry), and the screens fit 375 px with no sideways scroll
// (AC11). Runs on the desktop and the mobile project.

// The first load of each screen compiles modules on the dev server (slow on an NTFS bind mount),
// so waits get more room than the 5 s default.
const expect = baseExpect.configure({ timeout: 15_000 });

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1005-${stamp}@example.com`);
  await page
    .getByLabel("Password", { exact: true })
    .fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`Follow Builders ${stamp}`);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(
    page.getByRole("heading", { name: "Dashboard", exact: true }),
  ).toBeVisible();
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

test("log a call, set a follow-up, see it due and mark it done", async ({
  page,
}, testInfo) => {
  test.setTimeout(120_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  const contactName = `Fran Follow ${stamp}`;
  await signUpAndCreateCompany(page, stamp);

  // A lead with an inline contact (S1-003).
  await page.goto("/leads/new");
  await expect(
    page.getByRole("heading", { name: "New lead", exact: true }),
  ).toBeVisible();
  await page.getByRole("combobox", { name: "Contact 1" }).fill(contactName);
  await page.getByRole("option", { name: `Create '${contactName}'` }).click();
  await page.getByRole("button", { name: "Save lead" }).click();
  await expect(
    page.getByRole("heading", { name: contactName, exact: true }),
  ).toBeVisible();

  // AC12: no manual activity yet, but the creation entry is there.
  const timeline = page.getByRole("list", { name: "Timeline" });
  await expect(page.getByText("No notes yet")).toBeVisible();
  await expect(timeline.getByText("Lead created")).toBeVisible();
  await expect(page.getByText("No follow-up")).toBeVisible();

  // AC1, AC11: log a call with the quick-pick buttons.
  const composer = page.getByRole("form", { name: "Add to timeline" });
  await composer.getByRole("button", { name: "Call", exact: true }).click();
  await expect(
    composer.getByRole("button", { name: "Call", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await composer
    .getByRole("textbox", { name: "Call text" })
    .fill("Talked about the budget and timing.");
  await composer.getByRole("button", { name: "Add call" }).click();
  const first = timeline.getByTestId("timeline-entry").first();
  await expect(first).toContainText("Talked about the budget and timing.");
  await expect(first).toContainText("E2E Owner");
  await expect(page.getByText("No notes yet")).toBeHidden();
  await expectNoHorizontalScroll(page);

  // AC4: set a follow-up for the org's today (the dialog's default and minimum).
  const control = page.getByTestId("follow-up-control");
  await control.getByRole("button", { name: "Set follow-up" }).click();
  const dialog = page.getByRole("dialog", { name: "Set follow-up" });
  await dialog.getByLabel("Note (optional)").fill("Send the revised quote");
  await expect(
    dialog.getByRole("combobox", { name: "Assigned to" }),
  ).not.toHaveValue("");
  await dialog.getByRole("button", { name: "Save follow-up" }).click();
  await expect(dialog).toBeHidden();
  await expect(control.getByText(/^Follow up on /)).toBeVisible();
  await expect(control.getByText("Today", { exact: true })).toBeVisible();

  // AC5: the "Follow-ups due" list shows it under Today, linking back to the lead.
  await page.goto("/leads/follow-ups");
  await expect(
    page.getByRole("heading", { name: "Follow-ups due", exact: true }),
  ).toBeVisible();
  const todayGroup = page.getByRole("region", { name: "Today (1)" });
  await expect(
    todayGroup.getByRole("link", { name: contactName }),
  ).toBeVisible();
  await expect(todayGroup.getByText("Send the revised quote")).toBeVisible();
  await page.getByRole("button", { name: "Everyone" }).click();
  await expect(page.getByRole("region", { name: "Today (1)" })).toBeVisible();
  await expectNoHorizontalScroll(page);
  await todayGroup.getByRole("link", { name: contactName }).click();

  // Mark it done: the timeline records it and the list is empty again.
  await expect(
    page.getByRole("heading", { name: contactName, exact: true }),
  ).toBeVisible();
  await page
    .getByTestId("follow-up-control")
    .getByRole("button", { name: "Mark done" })
    .click();
  await expect(page.getByText("No follow-up")).toBeVisible();
  await expect(timeline.getByTestId("timeline-entry").first()).toContainText(
    "Follow-up done",
  );
  await page.goto("/leads/follow-ups");
  await expect(page.getByText("Nothing due")).toBeVisible();
  await expectNoHorizontalScroll(page);
});
