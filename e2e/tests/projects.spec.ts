import { expect, test, type Locator, type Page } from "@playwright/test";

// S1-008 AC12 (review round 1, A2): a project with a very long unbroken name and street fits a
// 375 px phone on the list (cards), the create sheet and the project page, and the desktop table.

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1008-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`S1-008 Builders ${stamp}`);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

/** No sideways scroll on the page, and nothing inside `scope` sticks out past the viewport. */
async function expectNoHorizontalOverflow(page: Page, scope: Locator) {
  const pageOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(pageOverflow).toBeLessThanOrEqual(0);
  const offenders = await scope.evaluate((root) => {
    const limit = document.documentElement.clientWidth + 1;
    const out: string[] = [];
    for (const el of [root, ...Array.from(root.querySelectorAll("*"))]) {
      const box = el.getBoundingClientRect();
      if (box.width === 0 || box.height === 0) continue;
      // Content inside its own horizontal scroller (the desktop table) is fine.
      if (el.closest("[data-slot='table-container']") && el !== root) continue;
      if (box.right > limit || box.left < -1) {
        out.push(`${el.tagName.toLowerCase()}.${el.className.toString().slice(0, 40)}`);
      }
    }
    return out;
  });
  expect(offenders).toEqual([]);
  // An element can also overflow its own box without moving it (text spilling out of a card).
  const spilled = await scope.evaluate((root) =>
    Array.from(root.querySelectorAll<HTMLElement>("li, dd, h1, a, span"))
      .filter((el) => !el.closest("[data-slot='table-container']"))
      .filter((el) => el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1)
      .filter((el) => getComputedStyle(el).overflowX === "visible")
      .map((el) => `${el.tagName.toLowerCase()}: ${(el.textContent ?? "").slice(0, 30)}`),
  );
  expect(spilled).toEqual([]);
}

test("a long unbroken name and address fit the list, create sheet and project page", async ({
  page,
}, testInfo) => {
  test.setTimeout(90_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  await signUpAndCreateCompany(page, stamp);

  const name = `Smith/Residence/Kitchen/${"Remodel".repeat(13)}`.slice(0, 120);
  const street = `https://example.com/${"VeryLongStreetToken".repeat(9)}`.slice(0, 200);

  await page.goto("/projects");
  await expect(page.getByRole("heading", { name: "Projects", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "New project" }).click();

  const sheet = page.getByRole("dialog", { name: "New project" });
  await expect(sheet).toBeVisible();
  await sheet.getByLabel("Project name").fill(name);
  await sheet.getByLabel("Street").fill(street);
  await sheet.getByLabel("City").fill("Springfield");
  await sheet.getByLabel("Contract type").selectOption("Fixed price");
  await expectNoHorizontalOverflow(page, sheet);
  await sheet.getByRole("button", { name: "Create project" }).click();
  await expect(sheet).toBeHidden();

  // The list (cards at 375 px, a table on desktop).
  const main = page.getByRole("main");
  const link = main.getByRole("link", { name });
  await expect(link).toBeVisible();
  await expect(main.getByText(`${street}, Springfield`)).toBeVisible();
  await expectNoHorizontalOverflow(page, main);

  // The project page.
  await link.click();
  // The first visit can wait on the dev server compiling the route.
  await expect(page).toHaveURL(/\/projects\/[0-9a-f-]{36}$/, { timeout: 15_000 });
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
  await expect(main.getByText("Fixed price")).toBeVisible();
  await expect(main.getByText(`${street}, Springfield`)).toBeVisible();
  await expectNoHorizontalOverflow(page, main);
});
