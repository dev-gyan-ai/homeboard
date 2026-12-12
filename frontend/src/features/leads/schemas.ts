import { z } from "zod";
import { ApiError, errorDetails } from "@/api/errors";
import type { components } from "@/api/schema";
import type { ContactPickerValue } from "@/features/contacts/ContactPicker";
import { EMAIL_MESSAGE, PHONE_MESSAGE } from "@/features/contacts/schemas";
import { MONEY_MESSAGES, moneyInputError, moneyMessage } from "@/lib/money";
import { LEAD_SOURCES, PROJECT_TYPES, type LeadSource, type ProjectType } from "./options";

type LeadOut = components["schemas"]["LeadOut"];
type LeadContactIn = components["schemas"]["LeadContactIn"];

export const MAX_LEAD_CONTACTS = 10;

export const CONTROL_CHARS_MESSAGE = "Remove special characters (such as tabs) from this text.";
export const CONFIDENCE_MESSAGE = "Enter a whole number from 0 to 100.";
export const PICK_CONTACT_MESSAGE = "Choose a contact or create a new one.";
export const PRIMARY_MESSAGE = "Mark exactly one contact as primary.";
export const DUPLICATE_CONTACT_MESSAGE = "This contact is already on the lead.";
export const CONTACT_COUNT_MESSAGE = `A lead needs between 1 and ${String(MAX_LEAD_CONTACTS)} contacts.`;
export const SALESPERSON_MESSAGE = "Choose a salesperson from your team.";
export const DATE_MESSAGE = "Enter a date between 2000-01-01 and 2100-12-31.";
// Same range as the API (S1-003 review A5).
export const SALE_DATE_MIN = "2000-01-01";
export const SALE_DATE_MAX = "2100-12-31";
export const CONTACT_NAME_MESSAGE = "Enter the contact's name (up to 120 characters).";

const PHONE_PATTERN = /^[0-9+().\- xX#]*$/;
/**
 * Control characters (Unicode Cc: U+0000-U+001F, U+007F-U+009F), which the backend rejects.
 * Multi-line fields allow newline, carriage return and tab.
 */
export function hasControlChars(value: string, allowLineBreaks = false): boolean {
  for (const char of value) {
    const code = char.charCodeAt(0);
    const control = code <= 0x1f || (code >= 0x7f && code <= 0x9f);
    if (control && !(allowLineBreaks && (char === "\n" || char === "\r" || char === "\t"))) {
      return true;
    }
  }
  return false;
}

const tooLong = (label: string, max: number) =>
  `${label} can be at most ${String(max)} characters.`;

const line = (label: string, max: number) =>
  z
    .string()
    .trim()
    .max(max, tooLong(label, max))
    .refine((v) => !hasControlChars(v), CONTROL_CHARS_MESSAGE);

const block = (label: string, max: number) =>
  z
    .string()
    .trim()
    .max(max, tooLong(label, max))
    .refine((v) => !hasControlChars(v, true), CONTROL_CHARS_MESSAGE);

/** One contact row of the form: the picked contact plus email/phone for an inline new one. */
export type LeadContactRow = {
  picked: ContactPickerValue | null;
  email: string;
  phone: string;
  /** Display only: an already linked contact that has since been archived. */
  archived: boolean;
};

const contactRowSchema = z.object({
  picked: z.custom<ContactPickerValue | null>(() => true),
  email: z.string().trim(),
  phone: z.string().trim(),
  archived: z.boolean(),
});

/** Mirrors the backend's `LeadCreate`/`LeadUpdate` rules (S1-003 AC1 to AC3). */
export const leadFormSchema = z
  .object({
    title: line("Title", 200),
    contacts: z.array(contactRowSchema),
    primaryIndex: z.number().int(),
    address: line("Address", 300),
    source: z.union([z.literal(""), z.enum(LEAD_SOURCES)]),
    projectType: z.union([z.literal(""), z.enum(PROJECT_TYPES)]),
    estimatedValue: z
      .string()
      .trim()
      .superRefine((value, ctx) => {
        if (value === "") return;
        const code = moneyInputError(value);
        if (code) ctx.addIssue({ code: "custom", message: MONEY_MESSAGES[code] });
      }),
    confidence: z
      .string()
      .trim()
      .refine((v) => v === "" || (/^[0-9]{1,3}$/.test(v) && Number(v) <= 100), CONFIDENCE_MESSAGE),
    projectedSaleDate: z
      .string()
      .refine(
        (v) =>
          v === "" || (/^\d{4}-\d{2}-\d{2}$/.test(v) && v >= SALE_DATE_MIN && v <= SALE_DATE_MAX),
        DATE_MESSAGE,
      ),
    salespersonUserId: z.string().nullable(),
    notes: block("Notes", 5000),
  })
  .superRefine((value, ctx) => {
    const count = value.contacts.length;
    if (count < 1 || count > MAX_LEAD_CONTACTS) {
      ctx.addIssue({ code: "custom", path: ["contacts", "root"], message: CONTACT_COUNT_MESSAGE });
    } else if (value.primaryIndex < 0 || value.primaryIndex >= count) {
      ctx.addIssue({ code: "custom", path: ["contacts", "root"], message: PRIMARY_MESSAGE });
    }
    const seen = new Set<string>();
    value.contacts.forEach((row, index) => {
      const picked = row.picked;
      if (!picked) {
        ctx.addIssue({
          code: "custom",
          path: ["contacts", index, "picked"],
          message: PICK_CONTACT_MESSAGE,
        });
        return;
      }
      if (picked.kind === "existing") {
        if (seen.has(picked.contact.id)) {
          ctx.addIssue({
            code: "custom",
            path: ["contacts", index, "picked"],
            message: DUPLICATE_CONTACT_MESSAGE,
          });
        }
        seen.add(picked.contact.id);
        return;
      }
      const name = picked.name.trim();
      if (name === "" || name.length > 120 || hasControlChars(name)) {
        ctx.addIssue({
          code: "custom",
          path: ["contacts", index, "picked"],
          message: CONTACT_NAME_MESSAGE,
        });
      }
      if (row.email !== "" && !z.email().safeParse(row.email).success) {
        ctx.addIssue({
          code: "custom",
          path: ["contacts", index, "email"],
          message: EMAIL_MESSAGE,
        });
      }
      if (row.phone.length > 40 || !PHONE_PATTERN.test(row.phone)) {
        ctx.addIssue({
          code: "custom",
          path: ["contacts", index, "phone"],
          message: PHONE_MESSAGE,
        });
      }
    });
  });

export type LeadFormValues = z.infer<typeof leadFormSchema>;

export const emptyContactRow: LeadContactRow = {
  picked: null,
  email: "",
  phone: "",
  archived: false,
};

export function emptyLeadValues(salespersonUserId: string | null): LeadFormValues {
  return {
    title: "",
    contacts: [{ ...emptyContactRow }],
    primaryIndex: 0,
    address: "",
    source: "",
    projectType: "",
    estimatedValue: "",
    confidence: "",
    projectedSaleDate: "",
    salespersonUserId,
    notes: "",
  };
}

export function leadToFormValues(lead: LeadOut): LeadFormValues {
  const primary = lead.contacts.findIndex((c) => c.is_primary);
  return {
    title: lead.title,
    contacts: lead.contacts.map((c) => ({
      picked: {
        kind: "existing",
        contact: { id: c.contact_id, display_name: c.display_name, type: c.type, email: c.email },
      },
      email: "",
      phone: "",
      archived: c.archived,
    })),
    primaryIndex: primary < 0 ? 0 : primary,
    address: lead.address ?? "",
    source: lead.source ?? "",
    projectType: lead.project_type ?? "",
    estimatedValue: lead.estimated_value ?? "",
    confidence: lead.confidence === null ? "" : String(lead.confidence),
    projectedSaleDate: lead.projected_sale_date ?? "",
    salespersonUserId: lead.salesperson?.id ?? null,
    notes: lead.notes ?? "",
  };
}

/** The request body fields (the same shape for create and edit). */
export type LeadPayload = {
  title: string | null;
  contacts: LeadContactIn[];
  address: string | null;
  source: LeadSource | null;
  project_type: ProjectType | null;
  estimated_value: string | null;
  confidence: number | null;
  projected_sale_date: string | null;
  salesperson_user_id: string | null;
  notes: string | null;
};

const orNull = (value: string) => (value.trim() === "" ? null : value.trim());

/** Form values to the API body. Money stays a string; blanks become null. */
export function toLeadPayload(values: LeadFormValues): LeadPayload {
  return {
    title: orNull(values.title),
    contacts: values.contacts.flatMap((row, index): LeadContactIn[] => {
      const isPrimary = index === values.primaryIndex;
      if (!row.picked) return [];
      if (row.picked.kind === "existing") {
        return [{ contact_id: row.picked.contact.id, is_primary: isPrimary }];
      }
      return [
        {
          new_contact: {
            name: row.picked.name.trim(),
            email: orNull(row.email),
            phone: orNull(row.phone),
          },
          is_primary: isPrimary,
        },
      ];
    }),
    address: orNull(values.address),
    source: values.source || null,
    project_type: values.projectType || null,
    estimated_value: orNull(values.estimatedValue),
    confidence: values.confidence.trim() === "" ? null : Number(values.confidence.trim()),
    projected_sale_date: values.projectedSaleDate || null,
    salesperson_user_id: values.salespersonUserId,
    notes: orNull(values.notes),
  };
}

/**
 * The fields of `next` that differ from `initial` (an edit sends only what changed, so it never
 * overwrites a field someone else edited in the meantime). `contacts` is all or nothing.
 */
export function changedFields(initial: LeadPayload, next: LeadPayload): Partial<LeadPayload> {
  const out: Partial<LeadPayload> = {};
  for (const key of Object.keys(next) as (keyof LeadPayload)[]) {
    if (JSON.stringify(initial[key]) !== JSON.stringify(next[key])) {
      Object.assign(out, { [key]: next[key] });
    }
  }
  return out;
}

/** Form paths a server error can point at. */
export type LeadFormPath =
  | "title"
  | "address"
  | "source"
  | "projectType"
  | "estimatedValue"
  | "confidence"
  | "projectedSaleDate"
  | "salespersonUserId"
  | "notes"
  | "contacts.root"
  | `contacts.${number}.picked`
  | `contacts.${number}.email`
  | `contacts.${number}.phone`;

const SIMPLE_FIELDS: Record<string, [LeadFormPath, string, number | null]> = {
  title: ["title", "Title", 200],
  address: ["address", "Address", 300],
  notes: ["notes", "Notes", 5000],
  source: ["source", "Source", null],
  project_type: ["projectType", "Project type", null],
  estimated_value: ["estimatedValue", "Estimated value", null],
  confidence: ["confidence", "Confidence", null],
  projected_sale_date: ["projectedSaleDate", "Projected sale date", null],
  salesperson_user_id: ["salespersonUserId", "Salesperson", null],
};

function simpleMessage(apiField: string, code: string | undefined): string {
  const entry = SIMPLE_FIELDS[apiField];
  if (!entry) return "Check this field and try again.";
  const [, label, max] = entry;
  if (code === "text_invalid") return CONTROL_CHARS_MESSAGE;
  switch (apiField) {
    case "source":
      return "Choose a source from the list.";
    case "project_type":
      return "Choose a project type from the list.";
    case "estimated_value":
      return moneyMessage(code);
    case "confidence":
      return CONFIDENCE_MESSAGE;
    case "projected_sale_date":
      return DATE_MESSAGE;
    case "salesperson_user_id":
      return SALESPERSON_MESSAGE;
    default:
      return max === null ? `Check the ${label.toLowerCase()}.` : tooLong(label, max);
  }
}

function contactsMessage(code: string | undefined): string {
  if (code === "primary_contact") return PRIMARY_MESSAGE;
  if (code === "duplicate_contact") return "Each contact can be added only once.";
  return CONTACT_COUNT_MESSAGE;
}

/**
 * Maps a 422's `details[]` onto form paths with plain wording (never the raw validator text).
 * Field paths: `body.<field>`, `body.contacts`, `body.contacts.<i>[.new_contact.<field>]`.
 */
export function leadServerErrors(err: unknown): [LeadFormPath, string][] {
  if (!(err instanceof ApiError) || err.status !== 422) return [];
  const out: [LeadFormPath, string][] = [];
  for (const detail of errorDetails(err)) {
    const field = detail.field?.replace(/^body\./, "");
    if (!field) continue;
    const simple = SIMPLE_FIELDS[field];
    if (simple) {
      out.push([simple[0], simpleMessage(field, detail.code)]);
      continue;
    }
    if (field === "contacts") {
      out.push(["contacts.root", contactsMessage(detail.code)]);
      continue;
    }
    const row = /^contacts\.(\d+)(?:\.(.+))?$/.exec(field);
    if (!row) continue;
    const index = Number(row[1]);
    const rest = row[2] ?? "";
    if (rest === "new_contact.email") {
      out.push([`contacts.${index}.email` as const, EMAIL_MESSAGE]);
    } else if (rest === "new_contact.phone") {
      out.push([`contacts.${index}.phone` as const, PHONE_MESSAGE]);
    } else if (rest.startsWith("new_contact")) {
      out.push([`contacts.${index}.picked` as const, CONTACT_NAME_MESSAGE]);
    } else {
      out.push([`contacts.${index}.picked` as const, PICK_CONTACT_MESSAGE]);
    }
  }
  return out;
}
