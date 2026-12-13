import { z } from "zod";
import { EMAIL_MESSAGE, PHONE_MESSAGE } from "@/features/contacts/schemas";
import { CONTROL_CHARS_MESSAGE, hasControlChars } from "@/features/leads/schemas";
import { PROJECT_TYPES } from "@/features/leads/options";
import type { LeadFormSubmission } from "./queries";

/** Limits mirror the backend's `LeadFormSubmission` (S1-006 AC4). */
export const NAME_MAX = 120;
export const EMAIL_MAX = 320;
export const PHONE_MAX = 40;
export const ADDRESS_MAX = 300;
export const MESSAGE_MAX = 2000;

const PHONE_PATTERN = /^[0-9+().\- xX#]*$/;

const singleLine = (max: number, tooLong: string) =>
  z
    .string()
    .trim()
    .max(max, tooLong)
    .refine((value) => !hasControlChars(value), CONTROL_CHARS_MESSAGE);

export const publicLeadFormSchema = z.object({
  name: singleLine(NAME_MAX, `Name can be at most ${String(NAME_MAX)} characters.`).refine(
    (value) => value !== "",
    "Enter your name.",
  ),
  email: z
    .string()
    .trim()
    .max(EMAIL_MAX, `Email can be at most ${String(EMAIL_MAX)} characters.`)
    .refine((value) => value !== "", "Enter your email address.")
    .refine((value) => value === "" || z.email().safeParse(value).success, EMAIL_MESSAGE),
  phone: z
    .string()
    .trim()
    .max(PHONE_MAX, `Phone can be at most ${String(PHONE_MAX)} characters.`)
    .regex(PHONE_PATTERN, PHONE_MESSAGE),
  address: singleLine(ADDRESS_MAX, `Address can be at most ${String(ADDRESS_MAX)} characters.`),
  project_type: z.union([z.literal(""), z.enum(PROJECT_TYPES)], {
    error: "Choose a project type from the list.",
  }),
  message: z
    .string()
    .trim()
    .max(MESSAGE_MAX, `Keep this to ${String(MESSAGE_MAX)} characters or fewer.`)
    .refine((value) => !hasControlChars(value, true), CONTROL_CHARS_MESSAGE),
  hp_k3x9: z.string(),
});

export type PublicLeadFormValues = z.infer<typeof publicLeadFormSchema>;

export const emptyPublicLeadFormValues: PublicLeadFormValues = {
  name: "",
  email: "",
  phone: "",
  address: "",
  project_type: "",
  message: "",
  hp_k3x9: "",
};

/** Form values to the request body; blank optional fields are left out. */
export function toSubmission(
  values: PublicLeadFormValues,
  submissionId: string,
): LeadFormSubmission {
  const body: LeadFormSubmission = {
    submission_id: submissionId,
    name: values.name,
    email: values.email,
  };
  if (values.phone) body.phone = values.phone;
  if (values.address) body.address = values.address;
  if (values.project_type) body.project_type = values.project_type;
  if (values.message) body.message = values.message;
  if (values.hp_k3x9) body.hp_k3x9 = values.hp_k3x9;
  return body;
}
