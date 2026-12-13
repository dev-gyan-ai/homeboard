import { expect, test, type Page } from "@playwright/test";

// S1-013: a real photo and a PDF are uploaded to object storage; the photo gets a thumbnail
// from the background job, opens in the viewer (Escape closes it and focus returns), appears
// in the Photos view under "Today", and the PDF opens in the in-app PDF viewer. Runs on
// desktop and on a 375 px touch screen.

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
// A valid 1x1 PNG: the job decodes it with Pillow and makes JPEG derivatives.
const PHOTO = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64",
);

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Previews Owner");
  await page.getByLabel("Email").fill(`e2e+s1013-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`Preview Builders ${stamp}`);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

/** Creates a project through the API with the browser's session (the projects UI is S1-008's). */
async function createProject(page: Page, name: string): Promise<string> {
  const me = await page.request.get("/api/v1/auth/me");
  expect(me.ok()).toBe(true);
  const { default_organization_id: orgId } = (await me.json()) as {
    default_organization_id: string;
  };
  const cookies = await page.context().cookies();
  const csrf = cookies.find((c) => c.name === "csrf_token")?.value ?? "";
  const response = await page.request.post("/api/v1/projects", {
    data: { name },
    headers: { "X-CSRF-Token": csrf, "X-Organization-Id": orgId },
  });
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: string }).id;
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

test("thumbnail, viewer, Photos view and PDF viewer", async ({ page }, testInfo) => {
  test.setTimeout(120_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  await signUpAndCreateCompany(page, stamp);
  const projectId = await createProject(page, `Preview project ${stamp}`);

  await page.goto(`/projects/${projectId}/files`);
  await expect(page.getByRole("heading", { name: "Files", exact: true })).toBeVisible({
    timeout: 15_000,
  });

  const upload = page.getByRole("button", { name: "Upload", exact: true });
  const touch = await page.evaluate(() => matchMedia("(pointer: coarse)").matches);
  const chooserEvent = page.waitForEvent("filechooser");
  await upload.click();
  if (touch) await page.getByRole("menuitem", { name: "Choose files" }).click();
  const chooser = await chooserEvent;
  await chooser.setFiles([
    { name: "Site plans.pdf", mimeType: "application/pdf", buffer: PDF },
    { name: "progress.png", mimeType: "image/png", buffer: PHOTO },
  ]);
  await expect(
    page.getByRole("region", { name: "Uploads" }).getByText("2 uploaded"),
  ).toBeVisible({ timeout: 30_000 });

  // AC1: until the background job has run the photo is a placeholder (still listed); then its
  // thumbnail appears in the list without a reload.
  await expect(page.getByRole("button", { name: "progress.png", exact: true })).toBeVisible();
  const thumb = page.getByRole("img", { name: "progress.png", exact: true });
  await expect(thumb).toBeVisible({ timeout: 60_000 });
  await expect.poll(() => thumb.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  expect(await thumb.getAttribute("src")).toContain("X-Amz-Signature=");

  // AC3, AC12: the photo opens in the viewer; Escape closes it and focus returns to it.
  const opener = page.getByRole("button", { name: "progress.png", exact: true });
  await opener.click();
  const viewer = page.getByRole("dialog", { name: "progress.png" });
  await expect(viewer.getByRole("img", { name: "progress.png" })).toBeVisible();
  for (const name of ["Download", "Close"]) {
    const box = await viewer.getByRole("button", { name }).boundingBox();
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  await expectNoHorizontalScroll(page);
  await page.keyboard.press("Escape");
  await expect(viewer).toBeHidden();
  await expect(opener).toBeFocused();

  // AC4: the Photos view groups the picture under "Today".
  await page.getByRole("button", { name: "Photos", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Today", level: 3 })).toBeVisible();
  const cell = page.getByRole("button", { name: "progress.png", exact: true });
  await expect(cell).toBeVisible();
  await expectNoHorizontalScroll(page);
  await cell.click();
  await expect(viewer.getByRole("img", { name: "progress.png" })).toBeVisible();
  await viewer.getByRole("button", { name: "Close" }).click();
  await expect(viewer).toBeHidden();

  // AC6: the camera button is there (the camera itself needs a phone).
  await expect(page.getByRole("button", { name: "Take photo" })).toBeVisible();

  // AC3: the PDF opens in the in-app viewer.
  await page.getByRole("button", { name: "List", exact: true }).click();
  await page.getByRole("button", { name: "Site plans.pdf", exact: true }).click();
  const pdf = page.getByRole("dialog", { name: "Site plans.pdf" });
  await expect(pdf.getByText("Page 1 of 1")).toBeVisible({ timeout: 30_000 });
  await expect(pdf.getByRole("button", { name: "Zoom in" })).toBeVisible();
  await expect(pdf.getByRole("button", { name: "Download" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(pdf).toBeHidden();
});
