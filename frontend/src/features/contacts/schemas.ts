import { z } from "zod";
import type { components } from "@/api/schema";

export type ContactType = components["schemas"]["ContactCreate"]["type"];
export const CONTACT_TYPES = ["client", "sub", "vendor"] as const satisfies readonly ContactType[];

export const CONTACT_TYPE_LABELS: Record<ContactType, string> = {
  client: "Client",
  sub: "Subcontractor",
  vendor: "Vendor",
};

export const NAME_OR_COMPANY_MESSAGE = "Enter a name or a company.";
export const EMAIL_MESSAGE = "Enter a valid email address.";
export const PHONE_MESSAGE = "Use only digits and + ( ) - . # x in the phone number.";

const PHONE_PATTERN = /^[0-9+().\-\s xX#]*$/;

const text = (max: number, label: string) =>
  z
    .string()
    .trim()
    .max(max, `${label} can be at most ${String(max)} characters.`);

/** Mirrors the backend's `ContactCreate` rules (S1-002 AC2); every text field is a string, "" = blank. */
export const contactFormSchema = z
  .object({
    type: z.enum(CONTACT_TYPES, { error: "Choose a contact type." }),
    name: text(120, "Name"),
    company: text(120, "Company"),
    email: text(320, "Email").refine(
      (value) => value === "" || z.email().safeParse(value).success,
      EMAIL_MESSAGE,
    ),
    phone: text(40, "Phone").regex(PHONE_PATTERN, PHONE_MESSAGE),
    // Length is checked below, and only while the Trade field is shown (not for clients).
    trade: z.string().trim(),
    address: text(300, "Address"),
    notes: text(2000, "Notes"),
  })
  .superRefine((value, ctx) => {
    if (value.name === "" && value.company === "") {
      ctx.addIssue({ code: "custom", path: ["name"], message: NAME_OR_COMPANY_MESSAGE });
    }
    if (value.type !== "client" && value.trade.length > 80) {
      ctx.addIssue({
        code: "custom",
        path: ["trade"],
        message: "Trade can be at most 80 characters.",
      });
    }
  });

export type ContactFormValues = z.infer<typeof contactFormSchema>;

export const emptyContactValues: ContactFormValues = {
  type: "client",
  name: "",
  company: "",
  email: "",
  phone: "",
  trade: "",
  address: "",
  notes: "",
};

export function contactToFormValues(
  contact: components["schemas"]["ContactOut"],
): ContactFormValues {
  return {
    type: contact.type,
    name: contact.name ?? "",
    company: contact.company ?? "",
    email: contact.email ?? "",
    phone: contact.phone ?? "",
    trade: contact.trade ?? "",
    address: contact.address ?? "",
    notes: contact.notes ?? "",
  };
}

/** Blank strings become null (clears the field on PATCH); trade is dropped for clients. */
export function toContactPayload(values: ContactFormValues) {
  const orNull = (value: string) => (value.trim() === "" ? null : value.trim());
  return {
    type: values.type,
    name: orNull(values.name),
    company: orNull(values.company),
    email: orNull(values.email),
    phone: orNull(values.phone),
    trade: values.type === "client" ? null : orNull(values.trade),
    address: orNull(values.address),
    notes: orNull(values.notes),
  };
}
