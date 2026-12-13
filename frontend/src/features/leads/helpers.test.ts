import { ApiError } from "@/api/errors";
import { DEFAULT_LEAD_FILTERS, hasActiveFilters, parseLeadsSearch, toLeadsSearch } from "./filters";
import { formatCalendarDate, formatTimestamp } from "./format";
import {
  LEAD_SOURCES,
  LEAD_SOURCE_LABELS,
  LEAD_STATUSES,
  LEAD_STATUS_LABELS,
  PROJECT_TYPES,
  PROJECT_TYPE_LABELS,
} from "./options";
import {
  changedFields,
  emptyLeadValues,
  hasControlChars,
  leadFormSchema,
  leadServerErrors,
  leadToFormValues,
  toLeadPayload,
  type LeadFormValues,
} from "./schemas";
import { makeLead } from "./testData";
import { getLeadsPrefs, leadsPrefsKey, setLeadsPrefs } from "./viewPreference";

const USER = "0198f0a0-0000-7000-8000-000000000001";
const ORG = "0198f0a0-0000-7000-8000-0000000000aa";
const SAM = "0198f0a0-0000-7000-8000-000000000002";

describe("options (S1-003 AC2)", () => {
  it("lists the fixed statuses, sources and project types with their labels", () => {
    expect(LEAD_STATUSES.map((s) => LEAD_STATUS_LABELS[s])).toEqual([
      "New",
      "Contacted",
      "Estimating",
      "Proposal Sent",
      "Won",
      "Lost",
    ]);
    expect(LEAD_SOURCES.map((s) => LEAD_SOURCE_LABELS[s])).toEqual([
      "Website form",
      "Referral",
      "Repeat client",
      "Home show",
      "Online ad",
      "Yard sign",
      "Other",
    ]);
    expect(PROJECT_TYPES.map((t) => PROJECT_TYPE_LABELS[t])).toEqual([
      "New build",
      "Remodel",
      "Addition",
      "Kitchen",
      "Bath",
      "Roofing",
      "Other",
    ]);
  });
});

describe("list filters in the URL (S1-003 AC4)", () => {
  it("round-trips through the URL params", () => {
    const filters = {
      statuses: ["contacted" as const, "won" as const],
      source: "referral" as const,
      salespersonId: SAM,
      projectType: "roofing" as const,
      q: "oak",
      sort: "projected_sale_date" as const,
      order: "asc" as const,
      possibleSpam: false,
    };
    expect(parseLeadsSearch(toLeadsSearch(filters)).filters).toEqual(filters);
    expect(toLeadsSearch(DEFAULT_LEAD_FILTERS)).toEqual({});
  });

  it("drops invalid values and accepts a single status", () => {
    const { filters, view } = parseLeadsSearch({
      status: "won",
      source: "carrier_pigeon",
      salespersonId: "not-a-uuid",
      sort: "title",
      order: "sideways",
      view: "list",
    });
    expect(filters).toEqual({ ...DEFAULT_LEAD_FILTERS, statuses: ["won"] });
    expect(view).toBe("list");
    expect(parseLeadsSearch(undefined).filters).toEqual(DEFAULT_LEAD_FILTERS);
    expect(parseLeadsSearch({ status: ["won", "won", "new", 3] }).filters.statuses).toEqual([
      "new",
      "won",
    ]);
  });

  it("treats a search with control characters as no search (review A2)", () => {
    for (const q of ["\u0001", "oak\u0000", "a\tb", "line\nbreak", "\u007f", "x\u0085y"]) {
      const { filters } = parseLeadsSearch({ q, source: "referral" });
      expect(filters).toEqual({ ...DEFAULT_LEAD_FILTERS, source: "referral" });
    }
    expect(parseLeadsSearch({ q: "  Oak Café  " }).filters.q).toBe("Oak Café");
    expect(parseLeadsSearch({ q: "x".repeat(101) }).filters.q).toBe("");
  });

  it("sorting alone is not a filter", () => {
    expect(hasActiveFilters({ ...DEFAULT_LEAD_FILTERS, sort: "estimated_value" })).toBe(false);
    expect(hasActiveFilters({ ...DEFAULT_LEAD_FILTERS, q: "x" })).toBe(true);
  });
});

describe("view preference storage (S1-004 AC6 groundwork)", () => {
  it("stores per user and organization and reads back only valid values", () => {
    setLeadsPrefs(USER, ORG, { view: "board", source: "referral" });
    expect(globalThis.localStorage.getItem(`bm.leads.prefs.${USER}.${ORG}`)).not.toBeNull();
    expect(getLeadsPrefs(USER, ORG)).toEqual({ view: "board", source: "referral" });
    expect(getLeadsPrefs(USER, SAM)).toBeNull();
    globalThis.localStorage.setItem(
      leadsPrefsKey(USER, ORG),
      JSON.stringify({ view: "grid", source: "x", projectType: "bath" }),
    );
    expect(getLeadsPrefs(USER, ORG)).toEqual({ view: "list", projectType: "bath" });
  });
});

describe("dates", () => {
  it("shows a calendar date without a time zone shift", () => {
    expect(formatCalendarDate("2027-01-01")).toBe("Jan 1, 2027");
    expect(formatCalendarDate("soon")).toBe("soon");
  });

  it("shows a timestamp in the given zone", () => {
    expect(formatTimestamp("2026-12-02T16:30:00Z", "America/Los_Angeles")).toBe(
      "Dec 2, 2026, 8:30 AM",
    );
    expect(formatTimestamp("nope", "UTC")).toBe("nope");
  });
});

function valid(overrides: Partial<LeadFormValues> = {}): LeadFormValues {
  return {
    ...emptyLeadValues(USER),
    contacts: [{ picked: { kind: "new", name: "Pat" }, email: "", phone: "", archived: false }],
    ...overrides,
  };
}

function messages(values: LeadFormValues): string[] {
  const result = leadFormSchema.safeParse(values);
  return result.success ? [] : result.error.issues.map((i) => i.message);
}

describe("lead form rules mirror the backend (S1-003 AC1, AC3)", () => {
  it("accepts money up to 12 digits and 2 decimals, as a string", () => {
    for (const value of ["", "0", "1000", "25000.5", "25000.50", "999999999999.99"]) {
      expect(messages(valid({ estimatedValue: value }))).toEqual([]);
    }
    expect(messages(valid({ estimatedValue: "1.005" }))).toEqual(["Use at most 2 decimal places"]);
    expect(messages(valid({ estimatedValue: "-1" }))).toEqual(["Amount can't be negative"]);
    expect(messages(valid({ estimatedValue: "1234567890123" }))).toEqual([
      "Enter an amount like 1250.00",
    ]);
    expect(messages(valid({ estimatedValue: "1e5" }))).toEqual(["Enter an amount like 1250.00"]);
    expect(toLeadPayload(valid({ estimatedValue: " 1000 " })).estimated_value).toBe("1000");
  });

  it("accepts a projected sale date from 2000 to 2100 only, like the API (review A5)", () => {
    for (const value of ["", "2000-01-01", "2027-04-01", "2100-12-31"]) {
      expect(messages(valid({ projectedSaleDate: value }))).toEqual([]);
    }
    for (const value of ["1999-12-31", "2101-01-01", "0001-01-01", "2027-04-01T00:00"]) {
      expect(messages(valid({ projectedSaleDate: value }))).toEqual([
        "Enter a date between 2000-01-01 and 2100-12-31.",
      ]);
    }
  });

  it("accepts confidence 0 to 100 as a whole number only", () => {
    for (const value of ["", "0", "100", "55"]) {
      expect(messages(valid({ confidence: value }))).toEqual([]);
    }
    for (const value of ["-1", "101", "50.5", "abc", "1000"]) {
      expect(messages(valid({ confidence: value }))).toEqual([
        "Enter a whole number from 0 to 100.",
      ]);
    }
    expect(toLeadPayload(valid({ confidence: "0" })).confidence).toBe(0);
    expect(toLeadPayload(valid({ confidence: "" })).confidence).toBeNull();
  });

  it("needs 1 to 10 contacts, each picked once, with a valid primary", () => {
    expect(messages(valid({ contacts: [] }))).toEqual(["A lead needs between 1 and 10 contacts."]);
    expect(messages(valid({ primaryIndex: 3 }))).toEqual(["Mark exactly one contact as primary."]);
    const erin = {
      picked: {
        kind: "existing" as const,
        contact: { id: SAM, display_name: "Erin", type: "client" as const, email: null },
      },
      email: "",
      phone: "",
      archived: false,
    };
    expect(messages(valid({ contacts: [erin, erin] }))).toEqual([
      "This contact is already on the lead.",
    ]);
    expect(
      messages(valid({ contacts: [{ picked: null, email: "", phone: "", archived: false }] })),
    ).toEqual(["Choose a contact or create a new one."]);
    expect(
      messages(
        valid({
          contacts: [
            {
              picked: { kind: "new", name: "x".repeat(121) },
              email: "",
              phone: "",
              archived: false,
            },
          ],
        }),
      ),
    ).toEqual(["Enter the contact's name (up to 120 characters)."]);
  });

  it("rejects control characters, allowing line breaks in notes", () => {
    expect(hasControlChars("a\u0000b")).toBe(true);
    expect(hasControlChars("a\nb")).toBe(true);
    expect(hasControlChars("a\nb\tc", true)).toBe(false);
    expect(hasControlChars("a\u0085b", true)).toBe(true);
    expect(messages(valid({ title: "Bad\u0007title" }))).toEqual([
      "Remove special characters (such as tabs) from this text.",
    ]);
    expect(messages(valid({ notes: "line one\nline two" }))).toEqual([]);
  });

  it("an edit sends only what changed", () => {
    const lead = makeLead();
    const initial = leadToFormValues(lead);
    const before = toLeadPayload(initial);
    expect(changedFields(before, toLeadPayload(initial))).toEqual({});
    expect(
      changedFields(before, toLeadPayload({ ...initial, title: "", source: "", notes: "New" })),
    ).toEqual({ title: null, source: null, notes: "New" });
    expect(changedFields(before, toLeadPayload({ ...initial, primaryIndex: 0 }))).toEqual({});
  });
});

describe("server errors become plain wording (S1-003 AC2, AC3)", () => {
  const err = (details: { field: string; code: string }[]) =>
    new ApiError({
      status: 422,
      message: "Request validation failed.",
      code: "validation_error",
      body: {
        error: {
          code: "validation_error",
          message: "Request validation failed.",
          details: details.map((d) => ({ ...d, message: "raw" })),
          request_id: "r",
        },
      },
    });

  it("maps every field path", () => {
    expect(
      leadServerErrors(
        err([
          { field: "body.title", code: "string_too_long" },
          { field: "body.address", code: "text_invalid" },
          { field: "body.project_type", code: "enum" },
          { field: "body.estimated_value", code: "money_negative" },
          { field: "body.confidence", code: "less_than_equal" },
          { field: "body.projected_sale_date", code: "date_from_datetime_parsing" },
          { field: "body.notes", code: "string_too_long" },
          { field: "body.contacts", code: "duplicate_contact" },
          { field: "body.contacts.1", code: "contact_choice" },
          { field: "body.contacts.2.new_contact.name", code: "string_too_short" },
          { field: "body.contacts.2.new_contact.phone", code: "string_pattern_mismatch" },
          { field: "body.nonsense", code: "x" },
        ]),
      ),
    ).toEqual([
      ["title", "Title can be at most 200 characters."],
      ["address", "Remove special characters (such as tabs) from this text."],
      ["projectType", "Choose a project type from the list."],
      ["estimatedValue", "Amount can't be negative"],
      ["confidence", "Enter a whole number from 0 to 100."],
      ["projectedSaleDate", "Enter a date between 2000-01-01 and 2100-12-31."],
      ["notes", "Notes can be at most 5000 characters."],
      ["contacts.root", "Each contact can be added only once."],
      ["contacts.1.picked", "Choose a contact or create a new one."],
      ["contacts.2.picked", "Enter the contact's name (up to 120 characters)."],
      ["contacts.2.phone", "Use only digits and + ( ) - . # x in the phone number."],
    ]);
  });

  it("ignores anything that isn't a 422", () => {
    expect(leadServerErrors(new Error("boom"))).toEqual([]);
    expect(leadServerErrors(new ApiError({ status: 500, message: "x", body: undefined }))).toEqual(
      [],
    );
  });
});

describe("possible spam filter (S1-007)", () => {
  it("round-trips through the URL and counts as an active filter", () => {
    const { filters } = parseLeadsSearch({ spam: true });
    expect(filters).toEqual({ ...DEFAULT_LEAD_FILTERS, possibleSpam: true });
    expect(toLeadsSearch(filters)).toEqual({ spam: true });
    expect(hasActiveFilters(filters)).toBe(true);
    expect(parseLeadsSearch({ spam: "yes" }).filters).toEqual(DEFAULT_LEAD_FILTERS);
    expect(toLeadsSearch(DEFAULT_LEAD_FILTERS)).toEqual({});
  });
});
