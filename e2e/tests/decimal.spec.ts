import { expect, test } from "@playwright/test";
import {
  divRoundHalfUp,
  format,
  mulRoundHalfUp,
  parse,
  pctOf,
  percentRatio,
  usd,
  usdDelta,
} from "../helpers/decimal";
import {
  linePrice,
  lineCost,
  lineMarkup,
  priceEstimate,
  type ModelLine,
} from "../helpers/estimate";

// Unit tests for the decimal helper (no browser). The worked examples are S2-003's
// (backend/tests/estimates/pricing/test_pricing.py).

function line(quantity: string, unitCost: string, markup: string | null): ModelLine {
  return {
    description: "x",
    quantity: parse(quantity, 3),
    unitCost: parse(unitCost, 2),
    markupPct: markup === null ? null : parse(markup, 2),
    lineType: "standard",
    included: false,
    taxable: true,
  };
}

test.describe("decimal helper", () => {
  test("parses and formats without floats", () => {
    expect(parse("12.5", 2)).toBe(1250n);
    expect(parse("0.005", 3)).toBe(5n);
    expect(format(1250n, 2)).toBe("12.50");
    expect(format(5n, 2)).toBe("0.05");
    expect(format(-1230n, 2)).toBe("-12.30");
    expect(() => parse("1.234", 2)).toThrow();
    expect(parse("1.230", 2)).toBe(123n);
  });

  test("rounds half-up: 0.005 -> 0.01 and 49.975 -> 49.98", () => {
    expect(divRoundHalfUp(5n, 10n)).toBe(1n);
    expect(divRoundHalfUp(4n, 10n)).toBe(0n);
    expect(mulRoundHalfUp(parse("2.5", 3), 3, parse("19.99", 2), 2, 2)).toBe(4998n);
    expect(mulRoundHalfUp(parse("1", 3), 3, parse("0.05", 2), 2, 2)).toBe(5n);
    expect(pctOf(parse("0.05", 2), parse("10", 2))).toBe(1n);
  });

  test("prices S2-003's worked lines", () => {
    const half = line("2.5", "19.99", "15.00");
    expect(format(lineCost(half), 2)).toBe("49.98");
    expect(format(lineMarkup(half, 0n), 2)).toBe("7.50");
    expect(format(linePrice(half, 0n), 2)).toBe("57.48");
    const tiny = line("1", "0.05", "10.00");
    expect(format(lineMarkup(tiny, 0n), 2)).toBe("0.01");
    const thirds = line("3", "33.33", "10.00");
    expect(format(lineCost(thirds), 2)).toBe("99.99");
    expect(format(linePrice(thirds, 0n), 2)).toBe("109.99");
  });

  test("totals: rounding once per line, tax once on the taxable subtotal", () => {
    const lines = [0, 1, 2].map(() => line("0.333", "1.00", "0.00"));
    const totals = priceEstimate(lines, 0n, 0n);
    expect(format(totals.cost, 2)).toBe("0.99");
    const taxed = priceEstimate([line("1", "10.00", "0.00")], 0n, parse("10.00", 2));
    expect(format(taxed.tax, 2)).toBe("1.00");
    expect(format(taxed.grand, 2)).toBe("11.00");
    expect(format(percentRatio(parse("44195.00", 2), parse("265170.00", 2)), 2)).toBe("16.67");
  });

  test("formats like the app", () => {
    expect(usd(parse("265170", 2))).toBe("$265,170.00");
    expect(usd(parse("0.5", 2))).toBe("$0.50");
    expect(usdDelta(parse("4250", 2))).toBe("+$4,250.00");
    expect(usdDelta(parse("-12.3", 2))).toBe("-$12.30");
    expect(usdDelta(0n)).toBe("$0.00");
  });
});
