import {
  contactFormSchema,
  emptyContactValues,
  NAME_OR_COMPANY_MESSAGE,
  toContactPayload,
  type ContactFormValues,
} from "./schemas";

function check(overrides: Partial<ContactFormValues>) {
  return contactFormSchema.safeParse({ ...emptyContactValues, name: "Dana", ...overrides });
}

function firstMessage(result: ReturnType<typeof check>, field: string): string | undefined {
  return result.error?.issues.find((issue) => issue.path[0] === field)?.message;
}

describe("contact form schema (S1-002 AC2)", () => {
  it("accepts a name alone or a company alone", () => {
    expect(check({}).success).toBe(true);
    expect(check({ name: "", company: "Acme Plumbing" }).success).toBe(true);
  });

  it("needs a name or a company, reported on the name field", () => {
    const result = check({ name: "  ", company: "" });
    expect(result.success).toBe(false);
    expect(firstMessage(result, "name")).toBe(NAME_OR_COMPANY_MESSAGE);
  });

  it("checks the email address when given", () => {
    expect(check({ email: "" }).success).toBe(true);
    expect(firstMessage(check({ email: "nope" }), "email")).toBe("Enter a valid email address.");
  });

  it("limits name and company to 120 and notes to 2000 characters", () => {
    expect(check({ name: "a".repeat(120) }).success).toBe(true);
    expect(firstMessage(check({ name: "a".repeat(121) }), "name")).toMatch(/at most 120/);
    expect(firstMessage(check({ company: "a".repeat(121) }), "company")).toMatch(/at most 120/);
    expect(firstMessage(check({ notes: "a".repeat(2001) }), "notes")).toMatch(/at most 2000/);
  });

  it("ignores a hidden over-long trade for clients but limits it for subs (review A6)", () => {
    const longTrade = "a".repeat(81);
    expect(check({ type: "client", trade: longTrade }).success).toBe(true);
    expect(firstMessage(check({ type: "sub", trade: longTrade }), "trade")).toMatch(/at most 80/);
    expect(check({ type: "vendor", trade: "a".repeat(80) }).success).toBe(true);
  });

  it("rejects letters in the phone number", () => {
    expect(check({ phone: "+1 (555) 010-2000 x12" }).success).toBe(true);
    expect(check({ phone: "call me" }).success).toBe(false);
  });

  it("sends blanks as null and drops the trade for clients", () => {
    const payload = toContactPayload({
      ...emptyContactValues,
      name: " Dana ",
      trade: "Plumbing",
    });
    expect(payload).toMatchObject({ name: "Dana", company: null, email: null, trade: null });
    expect(
      toContactPayload({ ...emptyContactValues, name: "Pat", type: "sub", trade: "Tile" }),
    ).toMatchObject({ trade: "Tile" });
  });
});
