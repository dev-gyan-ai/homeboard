import { makeProject, withoutMoney } from "@/test/projects";
import {
  createBody,
  EMPTY_FORM,
  formValuesFromProject,
  hasControlChars,
  MESSAGES,
  projectFormSchema,
  serverFieldMessage,
  updateBody,
  type ProjectFormValues,
} from "./form";

function errorsOf(values: Partial<ProjectFormValues>, mode: "create" | "edit" = "create") {
  const result = projectFormSchema(mode).safeParse({ ...EMPTY_FORM, name: "Oak", ...values });
  if (result.success) return {};
  return Object.fromEntries(result.error.issues.map((i) => [i.path.join("."), i.message]));
}

function parse(values: Partial<ProjectFormValues>, mode: "create" | "edit" = "create") {
  return projectFormSchema(mode).parse({ ...EMPTY_FORM, ...values });
}

describe("project form rules (AC1-AC3, mirroring the API's messages)", () => {
  it("needs a name of 1 to 120 characters after trimming", () => {
    expect(errorsOf({ name: "   " })).toEqual({ name: MESSAGES.name_required });
    expect(errorsOf({ name: "x".repeat(121) })).toEqual({ name: MESSAGES.name_too_long });
    expect(errorsOf({ name: "x".repeat(120) })).toEqual({});
    expect(parse({ name: "  Oak  " }).name).toBe("Oak");
  });

  it("lets the number be blank on create (auto-numbered) but not on edit", () => {
    expect(errorsOf({ number: "" })).toEqual({});
    expect(errorsOf({ number: " " }, "edit")).toEqual({ number: MESSAGES.number_required });
  });

  it("limits the number to 20 allowed characters", () => {
    expect(errorsOf({ number: "P-0001/A_2.b 3" })).toEqual({});
    expect(errorsOf({ number: "x".repeat(21) })).toEqual({ number: MESSAGES.number_too_long });
    expect(errorsOf({ number: "P#1" })).toEqual({ number: MESSAGES.number_invalid });
  });

  it("caps the address parts at the column lengths", () => {
    expect(errorsOf({ street: "x".repeat(201) })).toEqual({
      street: "Use at most 200 characters.",
    });
    expect(errorsOf({ city: "x".repeat(101) })).toEqual({ city: "Use at most 100 characters." });
    expect(errorsOf({ state: "x".repeat(51) })).toEqual({ state: "Use at most 50 characters." });
    expect(errorsOf({ postal_code: "x".repeat(21) })).toEqual({
      postal_code: "Use at most 20 characters.",
    });
  });

  it("rejects control characters like the API does", () => {
    expect(hasControlChars("Oak\u0000")).toBe(true);
    expect(hasControlChars("Oak\tSt")).toBe(true);
    expect(hasControlChars("Café ✓")).toBe(false);
    expect(errorsOf({ name: "Oak\u0007" })).toEqual({ name: MESSAGES.text_invalid });
    // Bidi embedding/override and isolate controls (review A4); neighbours stay allowed.
    for (const code of [0x202a, 0x202b, 0x202c, 0x202d, 0x202e, 0x2066, 0x2067, 0x2068, 0x2069]) {
      expect(hasControlChars(`a${String.fromCodePoint(code)}b`)).toBe(true);
    }
    expect(hasControlChars("a b c⁥d⁪e")).toBe(false);
    expect(errorsOf({ street: "Smith‮moc" })).toEqual({ street: MESSAGES.text_invalid });
  });

  it("contract value: optional, at most 2 decimals, not negative, kept as a string", () => {
    expect(errorsOf({ contract_value: "" })).toEqual({});
    expect(parse({ name: "Oak", contract_value: " 125000.5 " }).contract_value).toBe("125000.5");
    expect(errorsOf({ contract_value: "12.345" })).toEqual({
      contract_value: "Use at most 2 decimal places",
    });
    expect(errorsOf({ contract_value: "-5" })).toEqual({
      contract_value: "Amount can't be negative",
    });
    expect(errorsOf({ contract_value: "1,000" })).toEqual({
      contract_value: "Enter an amount like 1250.00",
    });
    expect(errorsOf({ contract_value: "1e5" })).toEqual({
      contract_value: "Enter an amount like 1250.00",
    });
  });

  it("rejects a projected completion earlier than the start date", () => {
    expect(errorsOf({ start_date: "2027-03-02", projected_completion_date: "2027-03-01" })).toEqual(
      { projected_completion_date: MESSAGES.completion_before_start },
    );
    expect(errorsOf({ start_date: "2027-03-02", projected_completion_date: "2027-03-02" })).toEqual(
      {},
    );
    expect(errorsOf({ projected_completion_date: "2027-03-01" })).toEqual({});
  });
});

describe("request bodies", () => {
  it("create: leaves blanks out and sends money as the typed string", () => {
    const values = parse({
      name: "Oak",
      street: "12 Oak St",
      contract_type: "cost_plus",
      contract_value: "125000.5",
      start_date: "2027-03-01",
    });
    expect(createBody(values, true)).toEqual({
      name: "Oak",
      address: { street: "12 Oak St", city: null, state: null, postal_code: null },
      contract_type: "cost_plus",
      contract_value: "125000.5",
      start_date: "2027-03-01",
    });
    expect(createBody(parse({ name: "Oak", number: "J-7" }), true)).toEqual({
      name: "Oak",
      number: "J-7",
    });
  });

  it("create: never sends the contract value for a role without financials.view (AC9)", () => {
    const values = parse({ name: "Oak", contract_type: "cost_plus", contract_value: "10" });
    // The contract type isn't a financial figure: it's still sent.
    expect(createBody(values, false)).toEqual({ name: "Oak", contract_type: "cost_plus" });
  });

  it("update: sends only changed fields; any address change sends all four parts", () => {
    const initial = formValuesFromProject(makeProject());
    const values = parse({ ...initial, name: "Renamed", city: "Shelbyville" }, "edit");
    expect(updateBody(values, initial, true)).toEqual({
      name: "Renamed",
      address: { street: "12 Oak St", city: "Shelbyville", state: "IL", postal_code: "62701" },
    });
    expect(updateBody(parse(initial, "edit"), initial, true)).toEqual({});
    // Spaces added around an unchanged value are not a change.
    expect(
      updateBody(parse({ ...initial, name: ` ${initial.name} ` }, "edit"), initial, true),
    ).toEqual({});
  });

  it("update: cleared optional fields become null", () => {
    const initial = formValuesFromProject(makeProject());
    const values = parse(
      {
        ...initial,
        contract_type: "",
        contract_value: "",
        start_date: "",
        projected_completion_date: "",
      },
      "edit",
    );
    expect(updateBody(values, initial, true)).toEqual({
      contract_type: null,
      contract_value: null,
      start_date: null,
      projected_completion_date: null,
    });
    // Without financials.view the contract value is never sent; the contract type still is.
    expect(updateBody(values, initial, false)).toEqual({
      contract_type: null,
      start_date: null,
      projected_completion_date: null,
    });
  });

  it("prefills the edit form; a hidden contract value stays empty (AC9)", () => {
    expect(formValuesFromProject(makeProject()).contract_value).toBe("125000.50");
    expect(formValuesFromProject(withoutMoney(makeProject())).contract_value).toBe("");
    expect(
      formValuesFromProject(makeProject({ contract_value: null, start_date: null })),
    ).toMatchObject({ contract_value: "", start_date: "" });
  });
});

describe("server field errors in plain words", () => {
  it("maps error codes, never the raw validator text", () => {
    expect(serverFieldMessage("number", "number_taken")).toBe(MESSAGES.number_taken);
    expect(serverFieldMessage("projected_completion_date", "completion_before_start")).toBe(
      MESSAGES.completion_before_start,
    );
    expect(serverFieldMessage("contract_value", "money_too_precise")).toBe(
      "Use at most 2 decimal places",
    );
    expect(serverFieldMessage("contract_value", "something_new")).toBe(
      "Enter an amount like 1250.00",
    );
    expect(serverFieldMessage("city", "string_too_long")).toBe("Use at most 100 characters.");
    expect(serverFieldMessage("start_date", "date_from_datetime_parsing")).toBe(
      MESSAGES.date_invalid,
    );
    expect(serverFieldMessage("name", "unknown_code")).toBe(MESSAGES.invalid);
  });
});
