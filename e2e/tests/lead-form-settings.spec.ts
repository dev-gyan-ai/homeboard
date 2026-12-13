import { expect as baseExpect, test, type Browser, type Page } from "@playwright/test";
import { resetPublicFormLimits } from "./rate-limits";

test.beforeEach(async () => {
  await resetPublicFormLimits();
});

// S1-007: the builder turns the website form on and off, copies its link and snippet, and
// creates a new link (AC1-AC5, AC9). Runs on the desktop and the 375 px mobile project.

const expect = baseExpect.configure({ timeout: 15_000 });
const DEFAULT_BASE_URL = "http://web-e2e:5173";

async function signUpAndCreateCompany(page: Page, stamp: string, company: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1007-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(company);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

async function keyOnScreen(page: Page): Promise<string> {
  const link = await page.getByLabel("Form link").inputValue();
  return link.split("/f/")[1] ?? "";
}

async function visitorSees(browser: Browser, baseURL: string, key: string): Promise<string> {
  const context = await browser.newContext({ baseURL });
  const visitor = await context.newPage();
  await visitor.goto(`/f/${key}`);
  const heading = await visitor.getByRole("heading", { level: 1 }).innerText();
  await context.close();
  return heading;
}

test("the builder manages the website form from the Leads area", async ({
  page,
  browser,
  baseURL,
}, testInfo) => {
  test.setTimeout(150_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  const company = `Settings Builders ${stamp}`;
  const base = baseURL ?? DEFAULT_BASE_URL;
  await signUpAndCreateCompany(page, stamp, company);

  // AC1, AC8: reached from the Leads area; a never-opened organization already has a link.
  await page.goto("/leads");
  await page.getByRole("link", { name: "Website form" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Website form" })).toBeVisible();
  const toggle = page.getByRole("switch", { name: "Accept website inquiries" });
  await expect(toggle).toBeChecked();
  const oldKey = await keyOnScreen(page);
  expect(oldKey).toHaveLength(22);
  const snippet = page.getByLabel("Embed snippet");
  await expect(snippet).toContainText(`<iframe src="`);
  await expect(snippet).toContainText(`/f/${oldKey}`);

  // AC9: no sideways page scroll (the snippet scrolls inside its own box); 44 px buttons.
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  for (const name of ["Copy link", "Copy snippet", "Create a new link"]) {
    const box = await page.getByRole("button", { name }).boundingBox();
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
  }

  // AC2: the exact text reaches the clipboard. The e2e app runs on plain http, where browsers
  // hide `navigator.clipboard`, so a recording stand-in takes its place (the screen handles the
  // missing API with the manual-copy message, covered by the unit tests).
  await page.evaluate(() => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {
        writeText: (text: string) => {
          (window as unknown as { __copied?: string }).__copied = text;
          return Promise.resolve();
        },
      },
    });
  });
  await page.getByRole("button", { name: "Copy snippet" }).click();
  await expect(page.getByText("Copied").first()).toBeVisible();
  const copied = await page.evaluate(() => (window as unknown as { __copied?: string }).__copied);
  expect(copied ?? "").toContain(`/f/${oldKey}`);
  expect(copied ?? "").toContain("<iframe");

  // AC5: Preview opens in a new tab.
  await expect(page.getByRole("link", { name: /Preview/ })).toHaveAttribute("target", "_blank");

  // AC3: off means the public form is "not available"; on restores it.
  expect(await visitorSees(browser, base, oldKey)).toBe(company);
  await toggle.click();
  await expect(toggle).not.toBeChecked();
  await expect(page.getByText("Preview unavailable while the form is off.")).toBeVisible();
  expect(await visitorSees(browser, base, oldKey)).toBe("This form isn't available.");
  await page.reload();
  await expect(page.getByRole("switch", { name: "Accept website inquiries" })).not.toBeChecked();
  await page.getByRole("switch", { name: "Accept website inquiries" }).click();
  await expect(page.getByRole("switch", { name: "Accept website inquiries" })).toBeChecked();
  expect(await visitorSees(browser, base, oldKey)).toBe(company);

  // AC4: a new link needs a confirmation; then the old address stops and the new one works.
  await page.getByRole("button", { name: "Create a new link" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("will stop working");
  await dialog.getByRole("button", { name: "Create new link" }).click();
  await expect(dialog).toBeHidden();
  await expect.poll(() => keyOnScreen(page)).not.toBe(oldKey);
  const newKey = await keyOnScreen(page);
  expect(await visitorSees(browser, base, oldKey)).toBe("This form isn't available.");
  expect(await visitorSees(browser, base, newKey)).toBe(company);
});
