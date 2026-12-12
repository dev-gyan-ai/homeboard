import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";

// S1-011: upload a PDF (and a phone-sized photo) straight to real object storage (MinIO), see
// them listed, and download the PDF through its short-lived signed link. Runs on desktop and on
// a 375 px touch screen.

const PDF = Buffer.from(
  "%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n",
);
// A ~3 MB "photo": JPEG markers around filler (AC11's typical phone upload).
const PHOTO = Buffer.concat([
  Buffer.from([0xff, 0xd8, 0xff, 0xe0]),
  Buffer.alloc(3 * 1024 * 1024, 0x42),
  Buffer.from([0xff, 0xd9]),
]);

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Files Owner");
  await page.getByLabel("Email").fill(`e2e+s1011-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`Files Builders ${stamp}`);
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

test("upload files to storage, list them and download one", async ({ page }, testInfo) => {
  test.setTimeout(90_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  await signUpAndCreateCompany(page, stamp);
  const projectId = await createProject(page, `Files project ${stamp}`);

  await page.goto(`/projects/${projectId}/files`);
  // A full page load; on a cold dev server the Files modules compile on first request.
  await expect(page.getByRole("heading", { name: "Files", exact: true })).toBeVisible({
    timeout: 15_000,
  });
  // AC12: the empty state.
  await expect(page.getByText("No files yet. Upload plans, permits or photos.")).toBeVisible();

  // AC1/AC11: the Upload button opens the picker (on a touch screen through its menu).
  const upload = page.getByRole("button", { name: "Upload", exact: true });
  const box = await upload.boundingBox();
  expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
  const touch = await page.evaluate(() => matchMedia("(pointer: coarse)").matches);
  const chooserEvent = page.waitForEvent("filechooser");
  await upload.click();
  if (touch) {
    await expect(page.getByRole("menuitem", { name: "Take photo" })).toBeVisible();
    await page.getByRole("menuitem", { name: "Choose files" }).click();
  }
  const chooser = await chooserEvent;
  expect(chooser.isMultiple()).toBe(true);
  const pdfName = "Site plans (rev 2).pdf";
  await chooser.setFiles([
    { name: pdfName, mimeType: "application/pdf", buffer: PDF },
    { name: "site-photo.jpg", mimeType: "image/jpeg", buffer: PHOTO },
  ]);

  // Both reach storage, are confirmed and appear in the list (AC1, AC11).
  const uploads = page.getByRole("region", { name: "Uploads" });
  await expect(uploads.getByText("2 uploaded")).toBeVisible({ timeout: 30_000 });
  await expect(uploads.getByText("Upload failed")).toHaveCount(0);
  await expect(page.getByRole("button", { name: pdfName, exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "site-photo.jpg", exact: true })).toBeVisible();
  await expect(page.getByText("3 MB").first()).toBeVisible();
  await expectNoHorizontalScroll(page);

  // AC5: Download goes through a signed link with a sensible file name and the same bytes.
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: `Actions for ${pdfName}` }).click();
  await page.getByRole("menuitem", { name: "Download" }).click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toBe(pdfName);
  expect(download.url()).toContain("X-Amz-Signature=");
  expect(download.url()).toMatch(/X-Amz-Expires=(\d{1,2}|[1-2]\d\d|300)(&|$)/);
  const saved = await download.path();
  expect(Buffer.compare(await readFile(saved), PDF)).toBe(0);

  // The list survives a reload: the files are stored, not just shown.
  await page.reload();
  await expect(page.getByRole("button", { name: pdfName, exact: true })).toBeVisible();
});
