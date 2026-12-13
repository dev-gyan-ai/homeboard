import { expect as baseExpect, test, type Browser, type Page } from "@playwright/test";
import { resetPublicFormLimits } from "./rate-limits";

test.beforeEach(async () => {
  await resetPublicFormLimits();
});

// S1-006: a visitor with no login or cookies sends the hosted form (AC1, AC2, AC4) and the builder
// sees the lead in the pipeline with the "New" marker (AC9); the form also works inside an iframe
// on another site (AC11); an unknown form shows the neutral page (AC6). Runs on the desktop and
// the 375 px mobile project (AC10).

const expect = baseExpect.configure({ timeout: 15_000 });
const DEFAULT_BASE_URL = "http://web-e2e:5173";

async function signUpAndCreateCompany(page: Page, stamp: string, company: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1006-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(company);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

/** The form key, read from the builder's own "Website form" settings screen (S1-007). */
async function formKey(page: Page): Promise<string> {
  await page.goto("/leads/website-form");
  const link = await page.getByLabel("Form link").inputValue();
  const key = link.split("/f/")[1];
  expect(key).toBeTruthy();
  return key ?? "";
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

/** The lead's row (desktop table) or card (phone): status "New" plus the unseen "New" marker. */
async function expectNewLeadInPipeline(page: Page, name: string) {
  await page.goto("/leads");
  await expect(page.getByRole("heading", { name: "Leads", exact: true })).toBeVisible();
  const row = page.locator("tr, li").filter({ hasText: name }).filter({ visible: true });
  await expect(row.getByRole("link", { name, exact: true })).toBeVisible();
  await expect(row.getByText("New", { exact: true })).toHaveCount(2);
}

/** A fresh browser with no cookies, sized like the current project. */
async function visitorPage(browser: Browser, page: Page, baseURL: string, hasTouch: boolean) {
  const context = await browser.newContext({
    baseURL,
    viewport: page.viewportSize() ?? { width: 1280, height: 720 },
    hasTouch,
  });
  return { context, visitor: await context.newPage() };
}

test("a visitor sends the public form and the builder sees the lead", async ({
  page,
  browser,
  baseURL,
}, testInfo) => {
  test.setTimeout(120_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  const company = `Form Builders ${stamp}`;
  const visitorName = `Vera Visitor ${stamp}`;
  await signUpAndCreateCompany(page, stamp, company);
  const key = await formKey(page);

  // AC1: no login needed; the page shows the company name.
  const { context, visitor } = await visitorPage(
    browser,
    page,
    baseURL ?? DEFAULT_BASE_URL,
    testInfo.project.use.hasTouch ?? false,
  );
  await visitor.goto(`/f/${key}`);
  await expect(visitor.getByRole("heading", { level: 1, name: company })).toBeVisible();
  await expectNoHorizontalScroll(visitor);

  // AC4: errors are inline and the typed values stay.
  await visitor.getByLabel("Email (required)").fill("not-an-email");
  await visitor.getByRole("button", { name: "Send" }).click();
  await expect(visitor.getByRole("alert")).toContainText("Name: Enter your name.");
  await expect(visitor.getByLabel("Email (required)")).toHaveValue("not-an-email");

  // AC2: valid details create the lead and show the thank-you message.
  await visitor.getByLabel("Name (required)").fill(visitorName);
  await visitor.getByLabel("Email (required)").fill(`vera-${stamp}@example.com`);
  await visitor.getByLabel("Phone (optional)").fill("(555) 010-2000");
  await visitor.getByLabel("Project address (optional)").fill("12 Oak Street");
  await visitor.getByLabel("Project type (optional)").selectOption("kitchen");
  await visitor.getByLabel("Tell us about your project (optional)").fill("A new kitchen, please.");
  await expectNoHorizontalScroll(visitor);
  await visitor.getByRole("button", { name: "Send" }).click();
  await expect(visitor.getByRole("status")).toContainText(`Thanks, ${company} will be in touch.`);
  expect(await context.cookies()).toEqual([]);
  await context.close();

  // AC9: the builder sees it in the pipeline, New, with the "New" marker.
  await expectNewLeadInPipeline(page, visitorName);
});

test.describe("embedded in another site", () => {
  test("the form works inside an iframe with no cookies", async ({
    page,
    playwright,
    baseURL,
  }, testInfo) => {
    test.setTimeout(120_000);
    const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}-frame`;
    const company = `Framed Builders ${stamp}`;
    const framedName = `Fran Framed ${stamp}`;
    await signUpAndCreateCompany(page, stamp, company);
    const key = await formKey(page);

    // AC11: a page on another site frames `/f/<key>`; no builder cookie is involved. The test's
    // "other site" is served by Playwright and treated as public, while the app runs on a private
    // compose address, so Chromium's Local Network Access check would block the frame. A real
    // embed is public-to-public, so this one browser runs with that check switched off.
    const embedBrowser = await playwright.chromium.launch({
      args: ["--disable-features=LocalNetworkAccessChecks"],
    });
    const embed = await embedBrowser.newContext();
    const host = await embed.newPage();
    const formUrl = new URL(`/f/${key}`, baseURL ?? DEFAULT_BASE_URL);
    await host.route("http://builder-site.example/contact.html", (route) =>
      route.fulfill({
        contentType: "text/html",
        body: `<!doctype html><title>Contact us</title><h1>Contact us</h1>
          <iframe title="Project request form" src="${formUrl.href}"
            style="width:100%;height:1400px;border:0"></iframe>`,
      }),
    );
    await host.goto("http://builder-site.example/contact.html");
    const frame = host.frameLocator("iframe[title='Project request form']");
    await expect(frame.getByRole("heading", { level: 1, name: company })).toBeVisible();
    await frame.getByLabel("Name (required)").fill(framedName);
    await frame.getByLabel("Email (required)").fill(`fran-${stamp}@example.com`);
    await frame.getByRole("button", { name: "Send" }).click();
    await expect(frame.getByRole("status")).toContainText(`Thanks, ${company} will be in touch.`);
    expect(await embed.cookies()).toEqual([]);
    await embed.close();
    await embedBrowser.close();

    await expectNewLeadInPipeline(page, framedName);
  });
});

test("an unknown form shows the neutral unavailable page", async ({ browser, baseURL }) => {
  const context = await browser.newContext({
    baseURL: baseURL ?? DEFAULT_BASE_URL,
  });
  const visitor = await context.newPage();
  await visitor.goto("/f/AAAAAAAAAAAAAAAAAAAAAA");
  await expect(
    visitor.getByRole("heading", {
      level: 1,
      name: "This form isn't available.",
    }),
  ).toBeVisible();
  await expect(visitor.getByRole("textbox")).toHaveCount(0);
  await context.close();
});

test.describe("honeypot (S1-006 review A2, S1-007)", () => {
  test("browser autofill of name, email and phone does not trip the honeypot", async ({
    page,
    browser,
    baseURL,
  }, testInfo) => {
    test.setTimeout(120_000);
    const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}-auto`;
    const company = `Autofill Builders ${stamp}`;
    const visitorName = `Auto Fill ${stamp}`;
    const email = `auto-${stamp}@example.com`;
    await signUpAndCreateCompany(page, stamp, company);
    const key = await formKey(page);
    const { context, visitor } = await visitorPage(
      browser,
      page,
      baseURL ?? DEFAULT_BASE_URL,
      false,
    );
    // The submit is answered here, not by the server: the public form allows five sends per
    // address and ten minutes, and the suite already spends them. What matters is what the
    // browser would send.
    let sent: Record<string, unknown> | null = null;
    await visitor.route("**/api/v1/public/lead-forms/*/submissions", async (route) => {
      sent = route.request().postDataJSON() as Record<string, unknown>;
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({ message: `Thanks, ${company} will be in touch.` }),
      });
    });
    await visitor.goto(`/f/${key}`);
    await expect(visitor.getByRole("heading", { level: 1, name: company })).toBeVisible();

    // Playwright's Chromium has no autofill to drive (its DevTools "Autofill" domain is missing),
    // so this stands in for one: like a browser or password manager, it fills every text input
    // whose name, id, label or autocomplete hint looks like a saved-address field (name, email,
    // phone, company, web address, street address), and, as Chrome often does, ignores
    // `autocomplete="off"`. A trap named "website" or "company" would be filled here; the real
    // honeypot carries no such signal and must stay empty.
    const matched = await visitor.evaluate(
      ({ name, mail }) => {
        const profile: [RegExp, string][] = [
          [/e-?mail/i, mail],
          [/phone|\btel\b/i, "(555) 010-2000"],
          [/company|organi[sz]ation/i, "Auto Fill Co"],
          [/website|web.?site|url|homepage/i, "https://autofill.example"],
          [/address|street/i, "12 Oak Street"],
          [/name/i, name],
        ];
        const setValue = (el: HTMLInputElement, value: string) => {
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(
            el,
            value,
          );
          el.dispatchEvent(new Event("input", { bubbles: true }));
        };
        const matched: string[] = [];
        for (const el of document.querySelectorAll<HTMLInputElement>(
          "input:not([type]), input[type=text], input[type=email], input[type=tel]",
        )) {
          const label = el.labels?.[0]?.textContent ?? "";
          const signals = [el.name, el.id, label, el.getAttribute("autocomplete") ?? "", el.type];
          const match = profile.find(([pattern]) => pattern.test(signals.join(" ")));
          if (match) {
            setValue(el, match[1]);
            matched.push(el.id);
          }
        }
        return matched;
      },
      { name: visitorName, mail: email },
    );
    expect(matched).toEqual(
      expect.arrayContaining(["lead-form-name", "lead-form-email", "lead-form-phone"]),
    );
    expect(matched).not.toContain("hp_k3x9");
    await expect(visitor.getByLabel("Name (required)")).toHaveValue(visitorName);
    await expect(visitor.getByLabel("Email (required)")).toHaveValue(email);
    await expect(visitor.getByLabel("Phone (optional)")).toHaveValue("(555) 010-2000");
    await expect(visitor.locator("#hp_k3x9")).toHaveValue("");

    await visitor.getByRole("button", { name: "Send" }).click();
    await expect(visitor.getByRole("status")).toContainText(`Thanks, ${company} will be in touch.`);
    await context.close();
    expect(sent).toMatchObject({ name: visitorName, email, phone: "(555) 010-2000" });
    expect(sent).not.toHaveProperty("hp_k3x9");
  });

  test("a filled honeypot is kept as possible spam that only the review filter shows", async ({
    page,
    browser,
    baseURL,
  }, testInfo) => {
    // One real send per run: the public form allows five per address and ten minutes, and the
    // other tests in this file use four.
    test.skip(testInfo.project.name !== "desktop-chromium", "spends one of the five sends");
    test.setTimeout(120_000);
    const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}-spam`;
    const company = `Spam Builders ${stamp}`;
    const botName = `Bot Visitor ${stamp}`;
    await signUpAndCreateCompany(page, stamp, company);
    const key = await formKey(page);
    const { context, visitor } = await visitorPage(
      browser,
      page,
      baseURL ?? DEFAULT_BASE_URL,
      false,
    );
    await visitor.goto(`/f/${key}`);
    await expect(visitor.getByRole("heading", { level: 1, name: company })).toBeVisible();
    await visitor.getByLabel("Name (required)").fill(botName);
    await visitor.getByLabel("Email (required)").fill(`bot-${stamp}@example.com`);
    await visitor.locator("#hp_k3x9").fill("https://spam.example", { force: true });
    await visitor.getByRole("button", { name: "Send" }).click();
    // The sender sees the same thank-you as anyone.
    await expect(visitor.getByRole("status")).toContainText(`Thanks, ${company} will be in touch.`);
    await context.close();

    // Not in the pipeline, not counted...
    await page.goto("/leads");
    await expect(page.getByRole("heading", { name: "Leads", exact: true })).toBeVisible();
    await expect(page.getByText("No leads yet")).toBeVisible();
    await expect(page.getByText(botName)).toHaveCount(0);
    await expect(page.getByRole("button", { name: "1 possible spam lead to review" })).toBeVisible();

    // ...but an Owner can review it, flagged.
    await page.goto("/leads?spam=true");
    await expect(page.getByRole("checkbox", { name: "Show possible spam only" })).toBeChecked();
    const row = page.locator("tr, li").filter({ hasText: botName }).filter({ visible: true });
    await expect(row.getByRole("link", { name: botName, exact: true })).toBeVisible();
    await expect(row.getByText("Possible spam")).toBeVisible();

    // "Not spam": the Owner decides it is real; it joins the pipeline with its contact.
    await row.getByRole("button", { name: `Not spam: ${botName}` }).click();
    await expect(row).toHaveCount(0);
    await page.goto("/leads");
    await expect(
      page.locator("tr, li").filter({ hasText: botName }).filter({ visible: true }).getByRole("link", {
        name: botName,
        exact: true,
      }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: /possible spam lead/ })).toHaveCount(0);
    await page.goto("/contacts");
    await expect(
      page.getByRole("link", { name: botName }).filter({ visible: true }).first(),
    ).toBeVisible();
  });
});
