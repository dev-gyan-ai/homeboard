import { type Locator, type Page, type TestInfo, test } from "@playwright/test";
import { format, parse, percentTextOf, usd, usdDelta, usdText } from "../helpers/decimal";
import {
  estimateIdFromUrl,
  expectTotal,
  expectTotals,
  lineGroup,
  linePrice,
  modelLine,
  priceEstimate,
  readSheetInputs,
  setLineField,
  type ModelLine,
} from "../helpers/estimate";
import {
  createLead,
  createOrg,
  expect,
  expectNoHorizontalScroll,
  expectedKitchenTotals,
  signInAs,
  type E2EUser,
  trackOrganization,
} from "../helpers/fixtures";

// S2-014, the Sprint 2 demo: a builder loads the Remodeler starter set, builds a kitchen-remodel
// estimate from the "Kitchen remodel" template, edits it, sends it, makes version 2, accepts it
// and reuses it as a template. Every expected figure is computed with exact decimals
// (helpers/decimal.ts) from the sheet's line inputs; the template's own total is the figure
// S2-011's backend test asserts (expected_totals.json). Each test signs up its own company.

test.describe.configure({ retries: 0 });

const DESKTOP = "desktop-chromium";
const MOBILE = "mobile-chromium";
const BUDGET_MS = 300_000; // AC9: from the start of the starter set to the accepted v2

function stampOf(testInfo: TestInfo): string {
  return `${String(Date.now())}-${String(testInfo.workerIndex)}-${String(testInfo.repeatEachIndex)}`;
}

/** Opens the Status menu of the estimate editor and picks an action. */
async function chooseStatus(page: Page, action: string): Promise<void> {
  await page.getByRole("button", { name: "Status" }).click();
  await page.getByRole("menuitem", { name: action, exact: true }).click();
}

async function expectVersionLabel(page: Page, text: RegExp): Promise<void> {
  await expect(page.getByTestId("version-label")).toHaveText(text);
}

/** Adds a line by hand to a group through the Add line dialog. */
async function addLineByHand(
  page: Page,
  group: string,
  line: { description: string; quantity: string; unitCost: string },
): Promise<void> {
  await page.getByRole("button", { name: `Add line to ${group}` }).click();
  const dialog = page.getByRole("dialog", { name: "Add line" });
  await dialog.getByLabel("Description").fill(line.description);
  await dialog.getByRole("button", { name: /^Cost code:/ }).click();
  const picker = page.getByRole("dialog", { name: "Cost code", exact: true });
  await picker.getByRole("list", { name: "Cost codes" }).getByRole("button").first().click();
  await dialog.getByLabel("Quantity").fill(line.quantity);
  await dialog.getByLabel("Unit", { exact: true }).fill("ea");
  await dialog.getByLabel("Unit cost").fill(line.unitCost);
  await dialog.getByRole("button", { name: "Add line", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(lineGroup(page, line.description)).toBeVisible();
}

test("Sprint 2 demo: a kitchen-remodel estimate from a template, edited, versioned and accepted", async ({
  page,
  browser,
  baseURL,
  request,
}, testInfo) => {
  test.skip(testInfo.project.name !== DESKTOP, "The desktop flow; the phone check is its own test");
  test.setTimeout(480_000);
  const stamp = stampOf(testInfo);
  const leadName = `E2E Kitchen ${stamp}`;
  const estimateName = `Kitchen remodel ${stamp}`;
  const expected = expectedKitchenTotals();

  // AC1: a fresh organization with an Owner, a Project Manager, an Office and a Field user (dev
  // login), and one lead created through the Leads screens.
  const org = await createOrg(request);
  await test.step("AC1: fresh company and a lead", async () => {
    trackOrganization(page);
    await signInAs(page, org.users.owner);
    await createLead(page, leadName);
  });
  const leadUrl = new URL(page.url()).pathname;

  // AC2: the starter set.
  const startedAt = Date.now();
  await test.step("AC2: load the Remodeler starter set", async () => {
    await page.goto("/catalog");
    await page.getByRole("link", { name: "Starter sets", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Starter sets", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Load Remodeler" }).click();
    const sheet = page.getByRole("dialog", { name: "Load Remodeler?" });
    await sheet.getByRole("button", { name: "Load starter set" }).click();
    const done = page.getByRole("dialog", { name: "Remodeler loaded" });
    await expect(done).toBeVisible();
    for (const row of ["Cost codes", "Items", "Templates"]) {
      await expect(
        done.locator("dl > div").filter({ hasText: row }),
        `${row}: expected a non-zero added count and nothing skipped`,
      ).toHaveText(new RegExp(`^${row}\\s*[1-9]\\d* added, 0 skipped$`));
    }
    await done.getByRole("button", { name: "Done" }).click();
    await expect(done).toBeHidden();

    // A second load reports everything as skipped.
    await page.getByRole("button", { name: "Load Remodeler" }).click();
    await page
      .getByRole("dialog", { name: "Load Remodeler?" })
      .getByRole("button", { name: "Load starter set" })
      .click();
    const again = page.getByRole("dialog", { name: "Remodeler loaded" });
    await expect(again).toBeVisible();
    for (const row of ["Cost codes", "Items", "Templates"]) {
      await expect(
        again.locator("dl > div").filter({ hasText: row }),
        `${row}: expected 0 added and a non-zero skipped count`,
      ).toHaveText(new RegExp(`^${row}\\s*0 added, [1-9]\\d* skipped$`));
    }
    await again.getByRole("button", { name: "Done" }).click();

    // Cost codes: a tree with the top-level divisions.
    await page.getByRole("link", { name: "Cost codes", exact: true }).click();
    const tree = page.getByRole("list", { name: "Cost codes" });
    for (const division of [
      "General requirements",
      "Site work and demolition",
      "Cabinets and countertops",
    ]) {
      await expect(tree.getByText(division, { exact: true })).toBeVisible();
    }

    // Items: all five cost types have entries.
    await page.getByRole("link", { name: "Items", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Items", exact: true })).toBeVisible();
    for (const [value, label] of [
      ["labor", "Labor"],
      ["material", "Material"],
      ["subcontractor", "Subcontractor"],
      ["equipment", "Equipment"],
      ["other", "Other"],
    ] as const) {
      await page.getByLabel("Cost type").selectOption(value);
      const rows = page.locator("tbody tr");
      await expect(rows.first(), `no ${label} items`).toBeVisible();
      await expect(rows.filter({ hasNotText: label }), `rows that are not ${label}`).toHaveCount(0);
    }

    // Templates: "Kitchen remodel".
    await page.goto("/estimates/templates");
    await expect(
      page.getByRole("list", { name: "Templates" }).getByRole("link", { name: "Kitchen remodel" }),
    ).toBeVisible();
  });

  // AC3: an estimate from the template on the lead.
  let estimateId = "";
  await test.step("AC3: start from the Kitchen remodel template", async () => {
    // The Project Manager does the estimating from here on.
    await signInAs(page, org.users.project_manager);
    await page.goto(leadUrl);
    await expect(page.getByRole("heading", { name: "Estimates", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Start from template" }).click();
    const sheet = page.getByRole("dialog", { name: "Start from template" });
    const card = sheet
      .getByRole("list", { name: "Templates" })
      .getByRole("button", { name: /^Kitchen remodel/ });
    await expect(card, "template card shows its total").toContainText(
      usdText(expected.grand_total),
    );
    await card.click();
    await sheet.getByLabel("Estimate name").fill(estimateName);
    await sheet.getByRole("button", { name: "Create estimate" }).click();
    await expect(page).toHaveURL(/\/estimates\/[0-9a-f-]{36}$/);
    estimateId = estimateIdFromUrl(page);
    await expect(page.getByRole("heading", { level: 1, name: estimateName })).toBeVisible();
    await expectVersionLabel(page, /^v1 of 1 · Draft$/);
    for (const group of ["Demolition", "Plumbing", "Cabinets", "Appliances"]) {
      await expect(page.getByRole("region", { name: group, exact: true })).toBeVisible();
    }

    // The template's recorded totals (the file S2-011's test asserts), as the app shows them.
    await expectTotal(page, "Cost total", usdText(expected.cost_total));
    await expectTotal(page, "Markup total", usdText(expected.markup_total));
    await expectTotal(page, "Markup % on cost", percentTextOf(expected.markup_pct));
    await expectTotal(page, "Margin %", percentTextOf(expected.margin_pct));
    await expectTotal(page, "Price subtotal", usdText(expected.price_subtotal));
    await expectTotal(page, "Grand total", usdText(expected.grand_total));

    // The same figures, recomputed from the line inputs with exact decimals.
    const inputs = await readSheetInputs(page, estimateId);
    // Tax: the template has a 0.00 rate, so the server string is exactly the recorded one and the
    // panel shows no tax row.
    expect(inputs.totals.tax, "tax (server string)").toBe(expected.tax);
    expect(inputs.estimate.tax_rate_pct, "tax rate (server string)").toBe("0.00");
    await expect(page.getByText(/^Tax at /)).toHaveCount(0);
    const model = priceEstimate(
      inputs.lines.map(modelLine),
      parse(inputs.estimate.global_markup_pct, 2),
      parse(inputs.estimate.tax_rate_pct, 2),
    );
    expect(format(model.grand, 2), "grand total recomputed from the lines").toBe(
      expected.grand_total,
    );
    expect(format(model.cost, 2), "cost total recomputed from the lines").toBe(expected.cost_total);
  });

  // AC4: edits, with every figure checked against exact decimal math.
  const sheet0 = await readSheetInputs(page, estimateId);
  const globalMarkup = parse(sheet0.estimate.global_markup_pct, 2);
  const lines: ModelLine[] = sheet0.lines.map(modelLine);
  const edit = (description: string, change: Partial<ModelLine>): void => {
    const at = lines.findIndex((l) => l.description === description);
    const current = lines[at];
    if (!current) throw new Error(`No line "${description}" in the template`);
    lines[at] = { ...current, ...change };
  };
  const HALF_CENT = "Half-cent fixture line";
  const OPTIONAL = "Optional wine fridge";
  const taxRate = "8.25";

  await test.step("AC4: edit quantities, markup, catalog lines, an optional line and tax", async () => {
    // A quantity.
    await setLineField(page, "Demolish cabinets, floor and soffits", "Quantity", "250.5");
    edit("Demolish cabinets, floor and soffits", { quantity: parse("250.5", 3) });
    await expectTotals(page, priceEstimate(lines, globalMarkup, 0n), "0.00");

    // One line's markup.
    await setLineField(page, "Crown molding", "Markup", "12.5");
    edit("Crown molding", { markupPct: parse("12.5", 2) });
    await expectTotals(page, priceEstimate(lines, globalMarkup, 0n), "0.00");

    // A line with a half cent: 2.5 x 19.99 = 49.975, which rounds half-up to 49.98.
    await addLineByHand(page, "Cleanup and closeout", {
      description: HALF_CENT,
      quantity: "2.5",
      unitCost: "19.99",
    });
    // An optional line that is not included in the total.
    await addLineByHand(page, "Appliances", {
      description: OPTIONAL,
      quantity: "1",
      unitCost: "1234.56",
    });
    await lineGroup(page, OPTIONAL).getByLabel("Line type").selectOption("optional");
    await expect(
      lineGroup(page, OPTIONAL).getByRole("switch", { name: "Include in total" }),
    ).not.toBeChecked();

    // Two items from the catalog.
    await page.getByRole("button", { name: "Add from catalog" }).click();
    const picker = page.getByRole("dialog", { name: "Add from catalog" });
    await picker.getByLabel("Search items").fill("tile");
    await picker.getByRole("checkbox", { name: "Tile setting labor", exact: true }).check();
    await picker.getByLabel("Quantity for Tile setting labor").fill("3");
    await picker.getByRole("checkbox", { name: "Floor tile, installed", exact: true }).check();
    await picker.getByLabel("Quantity for Floor tile, installed").fill("12.5");
    await picker.getByRole("button", { name: "Add 2 items" }).click();
    await expect(picker).toBeHidden();
    await expect(lineGroup(page, "Tile setting labor")).toBeVisible();
    await expect(lineGroup(page, "Floor tile, installed")).toBeVisible();

    // The added lines' inputs come from the server (a catalog item's price and markup are the
    // item's); what was typed must have been saved as typed.
    const sheet1 = await readSheetInputs(page, estimateId);
    const known = new Set(sheet0.lines.map((l) => l.id));
    const added = sheet1.lines.filter((l) => !known.has(l.id));
    const addedByName = new Map(added.map((l) => [l.description, l]));
    expect(added.map((l) => l.description).sort()).toEqual(
      [HALF_CENT, OPTIONAL, "Floor tile, installed", "Tile setting labor"].sort(),
    );
    const typed = (description: string, quantity: string, unitCost?: string): void => {
      const line = addedByName.get(description);
      if (!line) throw new Error(`"${description}" was not added`);
      expect(parse(line.quantity, 3), `${description} quantity`).toBe(parse(quantity, 3));
      if (unitCost !== undefined) {
        expect(parse(line.unit_cost, 2), `${description} unit cost`).toBe(parse(unitCost, 2));
      }
      lines.push(modelLine(line));
    };
    typed(HALF_CENT, "2.5", "19.99");
    typed(OPTIONAL, "1", "1234.56");
    typed("Tile setting labor", "3");
    typed("Floor tile, installed", "12.5");
    const optionalModel = lines.find((l) => l.description === OPTIONAL);
    expect(optionalModel?.lineType).toBe("optional");
    expect(optionalModel?.included).toBe(false);
    await expectTotals(page, priceEstimate(lines, globalMarkup, 0n), "0.00", { optional: true });

    // The tax rate.
    await page.getByLabel("Tax rate").fill(taxRate);
    await page.getByLabel("Tax rate").press("Enter");
    const totals = priceEstimate(lines, globalMarkup, parse(taxRate, 2));
    expect(totals.tax, "the demo needs some tax").toBeGreaterThan(0n);
    await expectTotals(page, totals, taxRate, { optional: true });
  });

  // AC5: the same figures after a reload; the optional total stays out of the grand total.
  await test.step("AC5: reload, then include the optional line", async () => {
    await page.reload();
    await expect(page.getByRole("heading", { level: 1, name: estimateName })).toBeVisible();
    const before = priceEstimate(lines, globalMarkup, parse(taxRate, 2));
    await expectTotals(page, before, taxRate, { optional: true });
    await expect(page.getByText("Optional total (not included)")).toBeVisible();
    expect(before.grand).toBe(before.subtotal + before.tax);

    await lineGroup(page, OPTIONAL).getByRole("switch", { name: "Include in total" }).click();
    const at = lines.findIndex((l) => l.description === OPTIONAL);
    const optional = lines[at];
    if (!optional) throw new Error("optional line missing");
    lines[at] = { ...optional, included: true };
    const after = priceEstimate(lines, globalMarkup, parse(taxRate, 2));
    // The grand total grows by the line's price plus the tax it adds.
    expect(after.grand - before.grand).toBe(
      linePrice(optional, globalMarkup) + (after.tax - before.tax),
    );
    await expectTotals(page, after, taxRate, { optional: true });
  });

  // AC6: sent, locked, version 2, history, accepted.
  const v1 = priceEstimate(lines, globalMarkup, parse(taxRate, 2));
  let v2 = v1;
  let v2Id = "";
  await test.step("AC6: send, lock, version 2, history, accept", async () => {
    await chooseStatus(page, "Mark as sent");
    await expectVersionLabel(page, /^v1 of 1 · Sent$/);
    await expect(
      page.getByText("This estimate is Sent. Create a new version to change it."),
    ).toBeVisible();
    await expect(page.getByLabel("Quantity")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Add from catalog" })).toHaveCount(0);
    await expectTotal(page, "Grand total", usd(v1.grand));

    await chooseStatus(page, "Create new version");
    await page.getByRole("button", { name: "Create new version" }).click();
    await expectVersionLabel(page, /^v2 of 2 · Draft$/);
    await expectTotal(page, "Grand total", usd(v1.grand));

    // Change v2: the half-cent line from 2.5 to 4.
    await setLineField(page, HALF_CENT, "Quantity", "4");
    edit(HALF_CENT, { quantity: parse("4", 3) });
    v2 = priceEstimate(lines, globalMarkup, parse(taxRate, 2));
    expect(v2.grand).not.toBe(v1.grand);
    await expectTotals(page, v2, taxRate, { optional: true });

    await page.getByRole("button", { name: "History" }).click();
    const history = page.getByRole("dialog", { name: "Version history" });
    const first = history.getByRole("link", { name: "Open version 1" });
    await expect(first, "v1 is Superseded with its old total").toContainText("Superseded");
    await expect(first).toContainText(usd(v1.grand));
    const second = history.getByRole("link", { name: "Open version 2" });
    await expect(second, "v2 shows the new total").toContainText(usd(v2.grand));
    await expect(history.getByTestId("delta-2"), "signed difference of v2 from v1").toHaveText(
      `${usdDelta(v2.grand - v1.grand)} vs previous`,
    );
    await page.keyboard.press("Escape");
    await expect(history).toBeHidden();

    await chooseStatus(page, "Mark as sent");
    await expectVersionLabel(page, /^v2 of 2 · Sent$/);
    await chooseStatus(page, "Mark as accepted");
    await page
      .getByRole("alertdialog", { name: "Mark this estimate as accepted?" })
      .getByRole("button", { name: "Mark as accepted" })
      .click();
    await expectVersionLabel(page, /^v2 of 2 · Accepted$/);
    // Accepted cannot be reopened: there is no Status menu left.
    await expect(page.getByRole("button", { name: "Status" })).toHaveCount(0);
    await expect(page.getByRole("menuitem", { name: /Reopen/ })).toHaveCount(0);

    // The Estimates list reflects the accepted version.
    await page.getByRole("link", { name: "Back to estimates" }).click();
    const row = page.getByRole("row").filter({ hasText: estimateName });
    await expect(row).toContainText("Accepted");
    await expect(row).toContainText("v2");
    await expect(row, "accepted v2's total").toContainText(usd(v2.grand));
    await expect(page.getByText("Total of accepted estimates:")).toContainText(usd(v2.grand));
  });
  const elapsed = Date.now() - startedAt;
  testInfo.annotations.push({ type: "duration_ms", description: String(elapsed) });
  expect(elapsed, "starter set to accepted v2, in ms (budget 5 minutes)").toBeLessThan(BUDGET_MS);

  // AC7: save as a template, start a second estimate from it on another lead.
  await test.step("AC7: template round trip", async () => {
    const templateName = `E2E Kitchen v2 ${stamp}`;
    await page
      .getByRole("row")
      .filter({ hasText: estimateName })
      .getByRole("link", { name: estimateName })
      .click();
    await expectVersionLabel(page, /^v2 of 2 · Accepted$/);
    v2Id = estimateIdFromUrl(page);
    await page.getByRole("button", { name: "Save as template" }).click();
    const dialog = page.getByRole("dialog", { name: "Save as template" });
    await dialog.getByLabel("Template name").fill(templateName);
    await dialog.getByRole("button", { name: "Save template" }).click();
    await expect(page.getByText(`Saved as template "${templateName}".`)).toBeVisible();

    await createLead(page, `E2E Second ${stamp}`);
    const secondName = `Second kitchen ${stamp}`;
    await page.getByRole("button", { name: "Start from template" }).click();
    const sheet = page.getByRole("dialog", { name: "Start from template" });
    await sheet.getByLabel("Search templates").fill(templateName);
    const card = sheet.getByRole("button", { name: new RegExp(templateName) });
    await expect(card, "the saved template's total").toContainText(usd(v2.grand));
    await card.click();
    await sheet.getByLabel("Estimate name").fill(secondName);
    await sheet.getByRole("button", { name: "Create estimate" }).click();
    await expect(page.getByRole("heading", { level: 1, name: secondName })).toBeVisible();
    await expectVersionLabel(page, /^v1 of 1 · Draft$/);
    await expectTotals(page, v2, taxRate, { optional: true });
  });

  // AC8: permissions in the browser, one context per user.
  const asUser = async (user: E2EUser): Promise<{ person: Page; close: () => Promise<void> }> => {
    const context = await browser.newContext({
      ...(baseURL ? { baseURL } : {}),
      viewport: page.viewportSize() ?? { width: 1280, height: 720 },
    });
    const person = await context.newPage();
    await signInAs(person, user);
    return { person, close: () => context.close() };
  };

  await test.step("AC8: Office sees the estimate read-only, with totals", async () => {
    const office = await asUser(org.users.office);
    try {
      await office.person.goto(`/estimates/${v2Id}`);
      await expect(
        office.person.getByRole("heading", { level: 1, name: estimateName }),
      ).toBeVisible();
      await expectTotal(office.person, "Grand total", usd(v2.grand));
      await expectTotal(office.person, "Price subtotal", usd(v2.subtotal));
      await expect(office.person.getByLabel("Quantity")).toHaveCount(0);
      await expect(office.person.getByRole("main").getByRole("textbox")).toHaveCount(0);
      for (const name of ["Status", "Save as template", "Add from catalog", "Save changes"]) {
        await expect(office.person.getByRole("button", { name })).toHaveCount(0);
      }
    } finally {
      await office.close();
    }
  });

  await test.step("AC8: Field has no Catalog or Estimates and is turned away", async () => {
    const field = await asUser(org.users.field);
    try {
      const nav = field.person.getByRole("navigation", { name: "Main navigation" });
      await expect(nav.getByRole("link", { name: "Dashboard", exact: true })).toBeVisible();
      await expect(nav.getByRole("link", { name: "Catalog", exact: true })).toHaveCount(0);
      await expect(nav.getByRole("link", { name: "Estimates", exact: true })).toHaveCount(0);
      await field.person.goto(`/estimates/${estimateId}`);
      await expect(field.person.getByText("You don't have access to this page")).toBeVisible();
      await expect(field.person.getByRole("heading", { level: 1, name: estimateName })).toHaveCount(
        0,
      );
    } finally {
      await field.close();
    }
  });

  await test.step("AC8: a second organization cannot see the estimates", async () => {
    const outsider = await asUser(org.other_org_owner);
    try {
      await outsider.person.goto("/estimates");
      await expect(
        outsider.person.getByRole("heading", { name: "Estimates", exact: true }),
      ).toBeVisible();
      await expect(outsider.person.getByText("No estimates yet")).toBeVisible();
      await expect(outsider.person.getByText(estimateName)).toHaveCount(0);
      await outsider.person.goto(`/estimates/${estimateId}`);
      await expect(outsider.person.getByText("Estimate not found")).toBeVisible();
      await expect(
        outsider.person.getByRole("heading", { level: 1, name: estimateName }),
      ).toHaveCount(0);
    } finally {
      await outsider.close();
    }
  });
});

// AC10: the phone-size check of the Sprint 2 screens.
const TAP = 44;

async function expectTapTarget(locator: Locator, what: string): Promise<void> {
  const target = locator.first();
  await expect(target, what).toBeVisible();
  const box = await target.boundingBox();
  expect(box, `${what}: no box`).not.toBeNull();
  expect(box?.height ?? 0, `${what} is shorter than ${String(TAP)} px`).toBeGreaterThanOrEqual(
    TAP - 0.5,
  );
}

test("Sprint 2 on a phone: starter set, catalog, estimate sheet, options and history at 375 px", async ({
  page,
  request,
}, testInfo) => {
  test.skip(testInfo.project.name !== MOBILE, "The 375 x 812 check runs in the mobile project");
  test.setTimeout(300_000);
  const stamp = stampOf(testInfo);
  const expected = expectedKitchenTotals();
  const estimateName = `Phone kitchen ${stamp}`;
  expect(page.viewportSize()).toEqual({ width: 375, height: 812 });

  trackOrganization(page);
  await signInAs(page, (await createOrg(request)).users.owner);
  await createLead(page, `E2E Phone ${stamp}`);
  const leadUrl = new URL(page.url()).pathname;
  await expectNoHorizontalScroll(page);

  await test.step("S2-012 starter set at 375 px", async () => {
    await page.goto("/catalog/starter-sets");
    await expect(page.getByRole("heading", { name: "Starter sets", exact: true })).toBeVisible();
    await expectNoHorizontalScroll(page);
    const load = page.getByRole("button", { name: "Load Remodeler" });
    await expectTapTarget(load, "Load Remodeler");
    await load.click();
    const sheet = page.getByRole("dialog", { name: "Load Remodeler?" });
    const confirm = sheet.getByRole("button", { name: "Load starter set" });
    await expectTapTarget(confirm, "Load starter set");
    await expectNoHorizontalScroll(page);
    await confirm.click();
    const done = page.getByRole("dialog", { name: "Remodeler loaded" });
    await expect(done).toBeVisible();
    await expectNoHorizontalScroll(page);
    await expectTapTarget(done.getByRole("button", { name: "Done" }), "Done");
    await done.getByRole("button", { name: "Done" }).click();
  });

  await test.step("S2-001 catalog screens at 375 px", async () => {
    for (const [path, heading] of [
      ["/catalog/cost-codes", "Cost codes"],
      ["/catalog/items", "Items"],
      ["/estimates/templates", "Templates"],
    ] as const) {
      await page.goto(path);
      await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
      await expectNoHorizontalScroll(page);
    }
    await page.goto("/catalog/items");
    await expectTapTarget(page.getByRole("button", { name: /^Filters/ }), "Items filters toggle");
  });

  await test.step("S2-005 and S2-010: a lead's estimate from the template", async () => {
    await page.goto(leadUrl);
    await expect(page.getByRole("heading", { name: "Estimates", exact: true })).toBeVisible();
    const start = page.getByRole("button", { name: "Start from template" });
    await expectTapTarget(start, "Start from template");
    await start.click();
    const sheet = page.getByRole("dialog", { name: "Start from template" });
    const card = sheet
      .getByRole("list", { name: "Templates" })
      .getByRole("button", { name: /^Kitchen remodel/ });
    await expectTapTarget(card, "template card");
    await expectNoHorizontalScroll(page);
    await card.click();
    await sheet.getByLabel("Estimate name").fill(estimateName);
    const create = sheet.getByRole("button", { name: "Create estimate" });
    await expectTapTarget(create, "Create estimate");
    await create.click();
    await expect(page.getByRole("heading", { level: 1, name: estimateName })).toBeVisible();
    await expectVersionLabel(page, /^v1 of 1 · Draft$/);
  });
  const estimateId = estimateIdFromUrl(page);

  await test.step("S2-006 and S2-008: edit a quantity, the totals bar follows", async () => {
    await expectNoHorizontalScroll(page);
    const bar = page.getByTestId("totals-bar-total");
    await expect(bar, "template total in the bar").toHaveText(usdText(expected.grand_total));

    const sheet0 = await readSheetInputs(page, estimateId);
    const globalMarkup = parse(sheet0.estimate.global_markup_pct, 2);
    const lines = sheet0.lines.map(modelLine);
    const demo = "Demolish cabinets, floor and soffits";
    const line = lineGroup(page, demo);
    await line.scrollIntoViewIfNeeded();
    const controls: [Locator, string][] = [
      [line.getByLabel("Quantity", { exact: true }), "Quantity"],
      [line.getByLabel("Unit", { exact: true }), "Unit"],
      [line.getByLabel("Unit cost", { exact: true }), "Unit cost"],
      [line.getByLabel("Markup", { exact: true }), "Markup"],
      [line.getByRole("button", { name: `Line actions for ${demo}` }), "Line actions"],
      [line.getByLabel("Line type"), "Line type"],
      [line.locator("label", { hasText: "Taxable" }), "Taxable switch"],
    ];
    for (const [control, what] of controls) {
      await expectTapTarget(control, `${what} on a line card`);
    }
    await setLineField(page, demo, "Quantity", "250.5");
    const at = lines.findIndex((l) => l.description === demo);
    const current = lines[at];
    if (!current) throw new Error("demolition line missing");
    lines[at] = { ...current, quantity: parse("250.5", 3) };
    const edited = priceEstimate(lines, globalMarkup, 0n);
    await expect(bar, `total after the edit (expected ${usd(edited.grand)})`).toHaveText(
      usd(edited.grand),
    );
    await expectNoHorizontalScroll(page);

    // Tax in the expanded totals.
    const toggle = page.getByRole("button", { name: /^Total/ });
    await expectTapTarget(toggle, "totals bar");
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expectTapTarget(page.getByLabel("Tax rate"), "Tax rate");
    await page.getByLabel("Tax rate").fill("8.25");
    await page.getByLabel("Tax rate").press("Enter");
    const taxed = priceEstimate(lines, globalMarkup, parse("8.25", 2));
    await expect(bar, `total with tax (expected ${usd(taxed.grand)})`).toHaveText(usd(taxed.grand));
    await expectTotals(page, taxed, "8.25", { optional: true });
    await expectNoHorizontalScroll(page);
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "false");

    // An optional line's "Include in total" switch.
    await line.getByLabel("Line type").selectOption("optional");
    const optional = lineGroup(page, demo);
    await expect(optional.getByRole("switch", { name: "Include in total" })).not.toBeChecked();
    await expectTapTarget(optional.locator("label", { hasText: "Include in total" }), "Include");
    await expectNoHorizontalScroll(page);
  });

  await test.step("S2-007: the catalog picker at 375 px", async () => {
    const open = page.getByRole("button", { name: "Add from catalog" });
    await open.scrollIntoViewIfNeeded();
    await expectTapTarget(open, "Add from catalog");
    await open.click();
    const picker = page.getByRole("dialog", { name: "Add from catalog" });
    await picker.getByLabel("Search items").fill("tile");
    const row = picker.getByRole("checkbox", { name: "Tile setting labor", exact: true });
    await expectTapTarget(picker.locator("label", { hasText: "Tile setting labor" }), "item row");
    await row.check();
    await expectTapTarget(picker.getByLabel("Quantity for Tile setting labor"), "item quantity");
    await expectTapTarget(picker.getByRole("button", { name: "Add 1 item" }), "Add 1 item");
    await expectNoHorizontalScroll(page);
    await page.keyboard.press("Escape");
    await expect(picker).toBeHidden();
  });

  await test.step("S2-009: status, history and save as template at 375 px", async () => {
    const status = page.getByRole("button", { name: "Status" });
    await status.scrollIntoViewIfNeeded();
    await expectTapTarget(status, "Status");
    await expectTapTarget(
      page.getByRole("button", { name: "Save as template" }),
      "Save as template",
    );
    await page.getByRole("button", { name: "History" }).click();
    const history = page.getByRole("dialog", { name: "Version history" });
    await expectTapTarget(history.getByRole("link", { name: "Open version 1" }), "version card");
    await expectNoHorizontalScroll(page);
    await page.keyboard.press("Escape");
    await expect(history).toBeHidden();
  });

  await test.step("S2-013: the estimates list at 375 px", async () => {
    await page.goto("/estimates");
    const card = page
      .getByRole("list", { name: "Estimates" })
      .getByRole("link", { name: estimateName });
    await expect(card).toBeVisible();
    await expectNoHorizontalScroll(page);
    // The link stretches over the whole card (a pseudo-element), so the card is the tap area.
    await expectTapTarget(card.locator("xpath=ancestor::li[1]"), "estimate card");
  });
});
