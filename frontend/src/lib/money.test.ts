import { formatMoney, moneyInputError, moneyInputSchema, moneyMessage } from "./money";

describe("formatMoney (S1-001)", () => {
  it.each([
    ["1234.50", "$1,234.50"],
    ["-5.00", "-$5.00"],
    ["0.00", "$0.00"],
    ["0", "$0.00"],
    ["7", "$7.00"],
    ["7.5", "$7.50"],
    ["999.99", "$999.99"],
    ["1000", "$1,000.00"],
    ["1234567.89", "$1,234,567.89"],
    ["-1234567.89", "-$1,234,567.89"],
    ["999999999999.99", "$999,999,999,999.99"],
    ["-0.00", "$0.00"],
    ["000123.40", "$123.40"],
  ])("%s -> %s", (input, expected) => {
    expect(formatMoney(input)).toBe(expected);
  });

  it("keeps every digit of amounts a float would round", () => {
    // 0.1 + 0.2 style float errors and 2^53 precision loss never apply: it is string-only.
    expect(formatMoney("9007199254740993.01")).toBe("$9,007,199,254,740,993.01");
  });

  it.each(["", "abc", "1.005", "1e3", "$5.00", "1,000.00", "+5", "5."])(
    "returns %j unchanged rather than guessing",
    (input) => {
      expect(formatMoney(input)).toBe(input);
    },
  );
});

describe("moneyInputSchema mirrors the backend MoneyInput (S1-001)", () => {
  it.each(["10", "10.5", "10.50", "0", "0.01", "999999999999.99", " 12.30 "])(
    "accepts %j",
    (input) => {
      const result = moneyInputSchema.safeParse(input);
      expect(result.success).toBe(true);
      expect(result.data).toBe(input.trim());
    },
  );

  it.each([
    ["-1", "Amount can't be negative"],
    ["-0.50", "Amount can't be negative"],
    ["1.005", "Use at most 2 decimal places"],
    ["1e3", "Enter an amount like 1250.00"],
    ["1234567890123", "Enter an amount like 1250.00"],
    ["", "Enter an amount like 1250.00"],
    ["abc", "Enter an amount like 1250.00"],
    ["1,250.00", "Enter an amount like 1250.00"],
    ["+5", "Enter an amount like 1250.00"],
    ["5.", "Enter an amount like 1250.00"],
    [".5", "Enter an amount like 1250.00"],
    ["١٢", "Enter an amount like 1250.00"],
  ])("rejects %j with %j", (input, message) => {
    const result = moneyInputSchema.safeParse(input);
    expect(result.success).toBe(false);
    expect(result.error?.issues[0]?.message).toBe(message);
  });

  it("rejects non-string values like JSON numbers", () => {
    expect(moneyInputSchema.safeParse(10).success).toBe(false);
    expect(moneyInputSchema.safeParse(10.5).success).toBe(false);
  });

  it("maps server codes to the same wording, never raw text", () => {
    expect(moneyMessage("money_negative")).toBe("Amount can't be negative");
    expect(moneyMessage("money_too_precise")).toBe("Use at most 2 decimal places");
    expect(moneyMessage("money_invalid")).toBe("Enter an amount like 1250.00");
    expect(moneyMessage("something_else")).toBe("Enter an amount like 1250.00");
    expect(moneyMessage(undefined)).toBe("Enter an amount like 1250.00");
    expect(moneyInputError("12.34")).toBeNull();
  });
});
