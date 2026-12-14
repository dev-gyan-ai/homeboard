import { expect, type Locator, type Page } from "@playwright/test";
import { organizationHeaders } from "./fixtures";
import { mulRoundHalfUp, parse, pctOf, percentRatio, percentText, usd } from "./decimal";

// The pricing rules of S2-003 on exact decimals, used to compute what the sheet must show.
// Inputs (quantity, unit cost, markup, flags) come from the line itself; totals are never read
// from the server.

export type LineType = "standard" | "allowance" | "optional" | "alternate";

/** One line's inputs: quantity at scale 3, money and percents at scale 2. */
export type ModelLine = {
  description: string;
  quantity: bigint;
  unitCost: bigint;
  /** null inherits the estimate's global markup. */
  markupPct: bigint | null;
  lineType: LineType;
  included: boolean;
  taxable: boolean;
};

export type ModelTotals = {
  cost: bigint;
  markup: bigint;
  subtotal: bigint;
  allowance: bigint;
  optional: bigint;
  alternates: bigint;
  taxable: bigint;
  tax: bigint;
  grand: bigint;
  markupPct: bigint;
  marginPct: bigint;
};

/** The parts of `GET /api/v1/estimates/{id}/sheet` the test reads: inputs only. */
export type SheetInputs = {
  estimate: { global_markup_pct: string; tax_rate_pct: string };
  totals: { tax: string; grand_total: string };
  lines: {
    id: string;
    description: string;
    quantity: string;
    unit_cost: string;
    markup_pct: string | null;
    line_type: LineType;
    is_included: boolean;
    is_taxable: boolean;
  }[];
};

export function modelLine(line: SheetInputs["lines"][number]): ModelLine {
  return {
    description: line.description,
    quantity: parse(line.quantity, 3),
    unitCost: parse(line.unit_cost, 2),
    markupPct: line.markup_pct === null ? null : parse(line.markup_pct, 2),
    lineType: line.line_type,
    included: line.is_included,
    taxable: line.is_taxable,
  };
}

export function lineCost(line: ModelLine): bigint {
  return mulRoundHalfUp(line.quantity, 3, line.unitCost, 2, 2);
}

export function lineMarkup(line: ModelLine, globalMarkupPct: bigint): bigint {
  return pctOf(lineCost(line), line.markupPct ?? globalMarkupPct);
}

export function linePrice(line: ModelLine, globalMarkupPct: bigint): bigint {
  return lineCost(line) + lineMarkup(line, globalMarkupPct);
}

export function priceEstimate(
  lines: readonly ModelLine[],
  globalMarkupPct: bigint,
  taxRatePct: bigint,
): ModelTotals {
  let cost = 0n;
  let markup = 0n;
  let subtotal = 0n;
  let allowance = 0n;
  let optional = 0n;
  let alternates = 0n;
  let taxable = 0n;
  for (const line of lines) {
    const c = lineCost(line);
    const m = lineMarkup(line, globalMarkupPct);
    const counted =
      line.lineType === "standard" ||
      line.lineType === "allowance" ||
      (line.lineType === "optional" && line.included);
    if (counted) {
      cost += c;
      markup += m;
      subtotal += c + m;
      if (line.taxable) taxable += c + m;
      if (line.lineType === "allowance") allowance += c + m;
    } else if (line.lineType === "optional") {
      optional += c + m;
    } else {
      alternates += c + m;
    }
  }
  const tax = pctOf(taxable, taxRatePct);
  return {
    cost,
    markup,
    subtotal,
    allowance,
    optional,
    alternates,
    taxable,
    tax,
    grand: subtotal + tax,
    markupPct: percentRatio(markup, cost),
    marginPct: percentRatio(markup, subtotal),
  };
}

/** Reads the sheet's inputs with the page's own session; the page must be signed in. */
export async function readSheetInputs(page: Page, estimateId: string): Promise<SheetInputs> {
  const response = await page.request.get(`/api/v1/estimates/${estimateId}/sheet`, {
    headers: organizationHeaders(page),
  });
  expect(response.ok(), `GET sheet answered ${String(response.status())}`).toBe(true);
  return (await response.json()) as SheetInputs;
}

export function estimateIdFromUrl(page: Page): string {
  const match = /\/estimates\/([0-9a-f-]{36})(?:$|[?#/])/.exec(page.url());
  if (!match?.[1]) throw new Error(`No estimate id in ${page.url()}`);
  return match[1];
}

/** The value cell of a row in the totals panel (the panel is a side panel on desktop). */
export function totalsValue(page: Page, label: string | RegExp): Locator {
  return page
    .getByTestId("totals-panel")
    .locator("dl > div")
    .filter({ has: page.getByText(label, typeof label === "string" ? { exact: true } : {}) })
    .locator("dd");
}

/** Asserts a total with a message that names the expected and the actual text. */
export async function expectTotal(
  page: Page,
  label: string | RegExp,
  expected: string,
): Promise<void> {
  const cell = totalsValue(page, label);
  await expect
    .poll(async () => ((await cell.count()) === 0 ? "(row not shown)" : await cell.innerText()), {
      message: `${String(label)}: expected ${expected}`,
    })
    .toBe(expected);
}

/** Every figure of the totals panel, checked against the model. */
export async function expectTotals(
  page: Page,
  totals: ModelTotals,
  taxRatePct: string,
  extras: { optional?: boolean } = {},
): Promise<void> {
  await expectTotal(page, "Cost total", usd(totals.cost));
  await expectTotal(page, "Markup total", usd(totals.markup));
  await expectTotal(page, "Margin %", percentText(totals.marginPct));
  await expectTotal(page, "Markup % on cost", percentText(totals.markupPct));
  await expectTotal(page, "Price subtotal", usd(totals.subtotal));
  if (parse(taxRatePct, 2) !== 0n) {
    await expectTotal(
      page,
      `Tax at ${percentText(parse(taxRatePct, 2))} (on ${usd(totals.taxable)})`,
      usd(totals.tax),
    );
  }
  if (extras.optional !== undefined) {
    if (extras.optional && totals.optional !== 0n) {
      await expectTotal(page, "Optional total (not included)", usd(totals.optional));
    }
  }
  await expectTotal(page, "Grand total", usd(totals.grand));
}

/** The editable group of one line, found by its description. */
export function lineGroup(page: Page, description: string): Locator {
  return page.getByRole("group", { name: `Line: ${description}`, exact: true });
}

/** Types a value into a field of a line and saves it (Enter), as the app's inputs expect. */
export async function setLineField(
  page: Page,
  description: string,
  label: "Quantity" | "Unit cost" | "Markup",
  value: string,
): Promise<void> {
  const field = lineGroup(page, description).getByLabel(label, { exact: true });
  await field.fill(value);
  await field.press("Enter");
}
