import { expect, test, type Page } from "@playwright/test";

// S1-009: the project's Team and Clients. A new project has only its creator on the team; the
// owner adds a client inline from the client picker (a full-screen sheet on a phone), sees it
// on the project and in the list, can't remove the last Owner or Project Manager, and removes
// the client again.

async function signUpAndCreateCompany(page: Page, stamp: string) {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("E2E Owner");
  await page.getByLabel("Email").fill(`e2e+s1009-${stamp}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("correct-horse-battery-staple-42");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Company name").fill(`S1-009 Builders ${stamp}`);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

test("add a client inline, keep the last manager, and remove the client", async ({
  page,
}, testInfo) => {
  test.setTimeout(90_000);
  const stamp = `${Date.now()}-${testInfo.project.name}-${testInfo.workerIndex}`;
  await signUpAndCreateCompany(page, stamp);

  const projectName = `People job ${stamp}`;
  const clientName = `Hana Homeowner ${stamp}`;
  await page.goto("/projects");
  await page.getByRole("button", { name: "New project" }).click();
  const create = page.getByRole("dialog", { name: "New project" });
  await create.getByLabel("Project name").fill(projectName);
  await create.getByRole("button", { name: "Create project" }).click();
  await expect(create).toBeHidden();
  await page.getByRole("main").getByRole("link", { name: projectName }).click();
  await expect(page).toHaveURL(/\/projects\/[0-9a-f-]{36}$/, {
    timeout: 15_000,
  });

  // Empty states (AC11).
  const team = page.getByRole("region", { name: "Team" });
  const clients = page.getByRole("region", { name: "Clients" });
  await expect(team.getByText("Only you are on this project")).toBeVisible({
    timeout: 15_000,
  });
  await expect(clients.getByText("No clients yet")).toBeVisible();

  // Create a client inline from the picker (AC2, AC10).
  await clients.getByRole("button", { name: "Add clients" }).click();
  const sheet = page.getByRole("dialog", { name: "Add clients" });
  await expect(sheet).toBeVisible();
  const viewport = page.viewportSize();
  const box = await sheet.boundingBox();
  if (viewport && viewport.width < 768 && box) {
    expect(box.width).toBeGreaterThanOrEqual(viewport.width - 1); // full screen on a phone
  }
  await sheet.getByRole("button", { name: "Create new client" }).click();
  const newClient = page.getByRole("dialog", { name: "New client" });
  await expect(newClient.getByRole("radio")).toHaveCount(0); // S1-015: clients only, no type choice
  await newClient.getByLabel("Name").fill(clientName);
  await newClient.getByLabel("Phone").fill("555-0100");
  await newClient.getByRole("button", { name: "Save and add client" }).click();
  await expect(newClient).toBeHidden();
  await expect(clients.getByText(clientName)).toBeVisible();
  await expect(clients.getByRole("link", { name: "555-0100" })).toBeVisible();

  // The only Owner on the team can't be removed (AC4).
  await team.getByRole("button", { name: "Remove E2E Owner from the team" }).click();
  await expect(
    page.getByText(
      "Add another Owner or Project Manager to this project before removing this person.",
    ),
  ).toBeVisible();
  await expect(team.getByText("E2E Owner")).toBeVisible();

  // The list shows the client name (AC9).
  await page.goto("/projects");
  await expect(page.getByRole("main").getByText(clientName)).toBeVisible();
  await page.getByRole("main").getByRole("link", { name: projectName }).click();

  // Remove the client again.
  await clients.getByRole("button", { name: `Remove ${clientName} from the clients` }).click();
  await expect(clients.getByText("No clients yet")).toBeVisible();
});
