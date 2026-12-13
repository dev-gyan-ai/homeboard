import { vi } from "vitest";
import {
  NUMBER_MESSAGES,
  formatMoneyDelta,
  formatPercent,
  formatQuantity,
  percentInputSchema,
  quantityInputSchema,
} from "./numbers";

function firstMessage(result: { success: boolean; error?: { issues: { message: string }[] } }) {
  return result.error?.issues[0]?.message;
}

describe("formatPercent", () => {
  it.each([
    ["12.5", "12.50%"],
    ["12.50", "12.50%"],
    ["0", "0.00%"],
    ["999.99", "999.99%"],
    ["007.1", "7.10%"],
  ])("%s -> %s", (input, expected) => {
    expect(formatPercent(input)).toBe(expected);
  });
  it("leaves odd text unchanged", () => {
    expect(formatPercent("abc")).toBe("abc");
    expect(formatPercent("1.234")).toBe("1.234");
  });
});

describe("formatQuantity", () => {
  it.each([
    ["2.500", "2.5"],
    ["3.000", "3"],
    ["0.250", "0.25"],
    ["10", "10"],
    ["0", "0"],
    ["1.005", "1.005"],
  ])("%s -> %s", (input, expected) => {
    expect(formatQuantity(input)).toBe(expected);
  });
  it("leaves odd text unchanged", () => {
    expect(formatQuantity("x")).toBe("x");
    expect(formatQuantity("-1")).toBe("-1");
  });
});

describe("formatMoneyDelta", () => {
  it.each([
    ["4250.00", "+$4,250.00"],
    ["-12.30", "-$12.30"],
    ["0.00", "$0.00"],
    ["-0.00", "$0.00"],
  ])("%s -> %s", (input, expected) => {
    expect(formatMoneyDelta(input)).toBe(expected);
  });
});

describe("never parses a float", () => {
  it("the helpers don't call parseFloat or Number", () => {
    const parse = vi.spyOn(Number, "parseFloat");
    const number = vi.spyOn(globalThis, "Number");
    formatPercent("12.5");
    formatQuantity("2.500");
    formatMoneyDelta("4250.00");
    percentInputSchema.safeParse("12.5");
    quantityInputSchema.safeParse("2.5");
    expect(parse).not.toHaveBeenCalled();
    expect(number).not.toHaveBeenCalled();
    vi.restoreAllMocks();
  });
});

describe("percentInputSchema matches the server (core/numbers.py)", () => {
  it.each(["0", "12.5", "999.99", "12.50"])("accepts %s and keeps the string", (value) => {
    expect(percentInputSchema.parse(value)).toBe(value);
  });
  it.each([
    ["1000", NUMBER_MESSAGES.percent_range],
    ["-1", NUMBER_MESSAGES.percent_range],
    ["12.345", NUMBER_MESSAGES.percent_too_precise],
    ["1e2", NUMBER_MESSAGES.percent_invalid],
    ["", NUMBER_MESSAGES.percent_invalid],
    ["5.", NUMBER_MESSAGES.percent_invalid],
  ])("rejects %j with %j", (value, message) => {
    expect(firstMessage(percentInputSchema.safeParse(value))).toBe(message);
  });
  it("uses the server wording verbatim", () => {
    expect(NUMBER_MESSAGES.percent_invalid).toBe("Enter a percent like 12.50");
    expect(NUMBER_MESSAGES.percent_range).toBe("Percent must be between 0 and 999.99");
    expect(NUMBER_MESSAGES.percent_too_precise).toBe("Use at most 2 decimal places");
  });
});

describe("quantityInputSchema matches the server (core/numbers.py)", () => {
  it.each(["2.5", "0", "999999999.999"])("accepts %s", (value) => {
    expect(quantityInputSchema.parse(value)).toBe(value);
  });
  it.each([
    ["1.0001", NUMBER_MESSAGES.quantity_too_precise],
    ["-0.5", NUMBER_MESSAGES.quantity_negative],
    ["1000000000", NUMBER_MESSAGES.quantity_range],
    ["1e2", NUMBER_MESSAGES.quantity_invalid],
  ])("rejects %j with %j", (value, message) => {
    expect(firstMessage(quantityInputSchema.safeParse(value))).toBe(message);
  });
  it("uses the server wording verbatim", () => {
    expect(NUMBER_MESSAGES.quantity_invalid).toBe("Enter a quantity like 2.5");
    expect(NUMBER_MESSAGES.quantity_negative).toBe("Quantity can't be negative");
    expect(NUMBER_MESSAGES.quantity_too_precise).toBe("Use at most 3 decimal places");
    expect(NUMBER_MESSAGES.quantity_range).toBe("Quantity must be less than 1,000,000,000");
  });
});
