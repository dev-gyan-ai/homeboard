import { expect as baseExpect, test, type Page } from "@playwright/test";
import { resetPublicFormLimits } from "./rate-limits";

test.beforeEach(async () => {
  await resetPublicFormLimits();
});

// Sprint 1 demo (roadmap): "A lead from the website form lands in the pipeline; upload plans to a
// project." One builder walks the whole story through the UI; a visitor with no cookies sends the
// website form. Runs on the desktop and the mobile project.

const expect = baseExpect.configure({ timeout: 15_000 });

const PDF = Buffer.from(
  [
    "%PDF-1.4",
    "1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj",
    "2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj",
    "3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj",
    "trailer<</Root 1 0 R/Size 4>>",
    "%%EOF",
    "",
  ].join("\n"),
);

async function signUpAndCreateCompany(page: Page, stamp: string, company: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Demo Owner");
  await page.getByLabel("Email").fill(`e2e+s1demo-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(company);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

/** The column for a stage; on a phone the stage selector picks which one is shown. */
async function column(page: Page, stage: string) {
  const selector = page.getByRole("group", { name: "Stage" });
  if (await selector.isVisible()) {
    await selector.getByRole("button", { name: new RegExp(`^${stage}`) }).click();
  }
  return page.getByRole("region", { name: stage, exact: true });
}

test("Sprint 1 demo: a website lead lands in the pipeline and plans are uploaded to a project", async ({
  page,
  browser,
  baseURL,
}, testInfo) => {
  test.setTimeout(180_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  const visitorName = `Dana Demo ${stamp}`;
  const projectName = `Demo Residence ${stamp}`;

  // 1. Sign up and create the company.
  await signUpAndCreateCompany(page, stamp, `Demo Builders ${stamp}`);

  // 2. The website form link from the Leads area.
  await page.goto("/leads/website-form");
  const link = await page.getByLabel("Form link").inputValue();
  const key = link.split("/f/")[1] ?? "";
  expect(key).not.toBe("");

  // 3. A visitor with no cookies fills in and sends the form.
  const context = await browser.newContext({
    ...(baseURL ? { baseURL } : {}),
    viewport: page.viewportSize() ?? { width: 1280, height: 720 },
  });
  const visitor = await context.newPage();
  await visitor.goto(`/f/${key}`);
  await visitor.getByLabel("Name (required)").fill(visitorName);
  await visitor.getByLabel("Email (required)").fill(`dana-${stamp}@example.com`);
  await visitor.getByRole("button", { name: "Send" }).click();
  await expect(visitor.getByRole("status")).toContainText("will be in touch");
  await context.close();

  // 4. The lead is in the pipeline: New column with the "New" marker, and on the home Leads card.
  await page.goto("/leads/board");
  await expect(page.getByRole("heading", { name: "Leads", exact: true })).toBeVisible();
  const newColumn = await column(page, "New");
  const card = newColumn.getByRole("listitem").filter({ hasText: visitorName });
  await expect(card).toBeVisible();
  await expect(card.getByText("New", { exact: true })).toBeVisible();

  await page.goto("/");
  const leadsCard = page.getByTestId("card-leads");
  await expect(leadsCard.getByText("New leads")).toBeVisible();
  await expect(leadsCard.getByText("No new leads")).toHaveCount(0);

  // 5. Create a project, upload a PDF of plans into the Plans folder and open it.
  await page.goto("/projects");
  await expect(page.getByRole("heading", { name: "Projects", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "New project" }).click();
  const sheet = page.getByRole("dialog", { name: "New project" });
  await sheet.getByLabel("Project name").fill(projectName);
  await sheet.getByRole("button", { name: "Create project" }).click();
  await expect(sheet).toBeHidden();
  await page.getByRole("main").getByRole("link", { name: projectName }).click();
  await expect(page).toHaveURL(/\/projects\/[0-9a-f-]{36}$/, { timeout: 30_000 });
  await expect(page.getByRole("heading", { level: 1, name: projectName })).toBeVisible();

  await page.goto(`${new URL(page.url()).pathname}/files`);
  await expect(page.getByRole("heading", { name: "Files", exact: true })).toBeVisible();
  // Open the Plans folder so the upload lands in it.
  await page.getByRole("button", { name: /^Plans \d+ file/ }).click();

  const touch = await page.evaluate(() => matchMedia("(pointer: coarse)").matches);
  const chooserEvent = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  if (touch) await page.getByRole("menuitem", { name: "Choose files" }).click();
  const chooser = await chooserEvent;
  const pdfName = "Floor plans.pdf";
  await chooser.setFiles([{ name: pdfName, mimeType: "application/pdf", buffer: PDF }]);
  await expect(
    page.getByRole("region", { name: "Uploads" }).getByText("1 uploaded"),
  ).toBeVisible({ timeout: 30_000 });
  const fileRow = page.getByRole("button", { name: pdfName, exact: true });
  await expect(fileRow).toBeVisible();

  // It is in Plans after a reload, and opens in the viewer.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Files", exact: true })).toBeVisible();
  await expect(fileRow).toBeVisible();
  await fileRow.click();
  const viewer = page.getByRole("dialog", { name: pdfName });
  await expect(viewer.getByText("Page 1 of 1")).toBeVisible({ timeout: 30_000 });
  await page.keyboard.press("Escape");
  await expect(viewer).toBeHidden();
});
