import { expect, test, type Page } from "@playwright/test";

// S1-012: the default folders appear, a file is moved into Plans with "Move to…", sharing is
// switched on for the file and then for the folder (with its confirmation), and a sub-folder is
// made and left again through the breadcrumb. Runs on desktop and on a 375 px touch screen.

const PDF = Buffer.from(
  "%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n",
);

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Folders Owner");
  await page.getByLabel("Email").fill(`e2e+s1012-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`Folder Builders ${stamp}`);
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

test("default folders, move a file, share it and its folder, nest a folder", async ({
  page,
}, testInfo) => {
  test.setTimeout(120_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  await signUpAndCreateCompany(page, stamp);
  const projectId = await createProject(page, `Folders project ${stamp}`);

  await page.goto(`/projects/${projectId}/files`);
  await expect(page.getByRole("heading", { name: "Files", exact: true })).toBeVisible({
    timeout: 15_000,
  });

  // AC1: the four default folders are there (a tree on a desktop, a list on a phone).
  for (const name of ["Plans", "Contracts", "Permits", "Photos"]) {
    // "Photos" is also the name of the List/Photos toggle (S1-013): match "Photos 0 files".
    await expect(
      page.getByRole("button", { name: new RegExp(`^${name} \\d+ file`) }),
    ).toBeVisible();
  }

  // Upload one PDF (unfiled).
  const chooserEvent = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  const touch = await page.evaluate(() => matchMedia("(pointer: coarse)").matches);
  if (touch) await page.getByRole("menuitem", { name: "Choose files" }).click();
  const chooser = await chooserEvent;
  const pdfName = "Floor plan.pdf";
  await chooser.setFiles([{ name: pdfName, mimeType: "application/pdf", buffer: PDF }]);
  await expect(page.getByRole("button", { name: pdfName, exact: true })).toBeVisible({
    timeout: 30_000,
  });

  // AC4: Move to… Plans. The file leaves the top level and is in Plans after a reload.
  await page.getByRole("button", { name: `Actions for ${pdfName}` }).click();
  await page.getByRole("menuitem", { name: "Move to…" }).click();
  const sheet = page.getByRole("dialog", { name: /Move Floor plan\.pdf/ });
  const plansRow = sheet.getByRole("button", { name: "Plans", exact: true });
  const rowBox = await plansRow.boundingBox();
  expect(rowBox?.height ?? 0).toBeGreaterThanOrEqual(44); // AC11
  await plansRow.click();
  await expect(page.getByRole("button", { name: pdfName, exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: /^Plans/ }).first().click();
  await expect(page.getByRole("button", { name: pdfName, exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: pdfName, exact: true })).toBeVisible();

  // AC5: share the file with the client; its badge shows.
  await page.getByRole("button", { name: `Actions for ${pdfName}` }).click();
  await page.getByRole("menuitemcheckbox", { name: "Share with client" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("Shared with client").first()).toBeVisible();

  // AC7: from the top, sharing the folder asks first and says how many files are already shared.
  const trail = page.getByRole("navigation", { name: "Breadcrumb" });
  await trail.getByRole("button", { name: "Files" }).click();
  await page.getByRole("button", { name: "Actions for folder Plans" }).click();
  await page.getByRole("menuitemcheckbox", { name: "Share with client" }).click();
  const confirm = page.getByRole("alertdialog");
  await expect(
    confirm.getByText("This shares the folder. 1 of 1 files inside are marked shared"),
  ).toBeVisible();
  await confirm.getByRole("button", { name: "Share with client" }).click();
  await expect(confirm).toHaveCount(0);
  await expect(page.getByLabel("Shared with client").first()).toBeVisible();

  // AC2, AC12: a sub-folder inside Plans, and the breadcrumb leads back to the top.
  await page.getByRole("button", { name: /^Plans/ }).first().click();
  await page.getByRole("button", { name: "New folder" }).click();
  const name = page.getByLabel("Folder name");
  await name.fill("Structural");
  await name.press("Enter");
  await expect(page.getByRole("button", { name: /^Structural/ })).toBeVisible();
  await page.getByRole("button", { name: /^Structural/ }).first().click();
  await expect(page.getByText("This folder is empty")).toBeVisible();
  const crumbs = page.getByRole("navigation", { name: "Breadcrumb" });
  await expect(crumbs.getByText("Structural")).toBeVisible();
  await crumbs.getByRole("button", { name: "Files" }).click();
  await expect(page.getByRole("button", { name: /^Plans/ }).first()).toBeVisible();
  await expect(page.getByText("This folder is empty")).toHaveCount(0);
});
