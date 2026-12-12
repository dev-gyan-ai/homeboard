import type { UseFormReturn } from "react-hook-form";
import { z } from "zod";
import { ApiError, errorDetails } from "@/api/errors";
import { MONEY_MESSAGES, moneyInputError, moneyMessage } from "@/lib/money";
import type { ProjectCreateBody, ProjectUpdateBody } from "./api";
import { CONTRACT_TYPES, contractValueOf, type Project } from "./options";

/**
 * The create/edit form (S1-008): every field is a string while editing; money stays a string
 * from the input to the request body and is never parsed into a number. Messages match the
 * backend's (`app/modules/projects/schemas.py`, `core/money.py`).
 */

export const MESSAGES = {
  name_required: "Project name is required.",
  name_too_long: "Use at most 120 characters.",
  number_required: "Project number can't be empty.",
  number_too_long: "Use at most 20 characters.",
  number_invalid: "Use letters, digits, spaces and - _ / . only.",
  number_taken: "This project number is already used. Choose another or leave it blank.",
  text_invalid: "Remove control characters from this text.",
  completion_before_start: "Projected completion can't be earlier than the start date.",
  date_invalid: "Enter a valid date.",
  contract_type_invalid: "Choose Fixed price or Cost-plus.",
  invalid: "Check this field.",
} as const;

const NUMBER_RE = /^[A-Za-z0-9\-_/. ]+$/;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
/**
 * Control characters (Unicode Cc), lone surrogates and bidi embedding/override/isolate controls
 * (U+202A–U+202E, U+2066–U+2069), which the backend rejects (`text_invalid`).
 */
export function hasControlChars(value: string): boolean {
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0;
    if (
      code < 0x20 ||
      (code >= 0x7f && code <= 0x9f) ||
      (code >= 0xd800 && code <= 0xdfff) ||
      (code >= 0x202a && code <= 0x202e) ||
      (code >= 0x2066 && code <= 0x2069)
    ) {
      return true;
    }
  }
  return false;
}

export const MAX_LENGTHS = {
  name: 120,
  number: 20,
  street: 200,
  city: 100,
  state: 50,
  postal_code: 20,
} as const;

function tooLong(max: number): string {
  return `Use at most ${String(max)} characters.`;
}

function text(max: number) {
  return z
    .string()
    .trim()
    .max(max, tooLong(max))
    .refine((value) => !hasControlChars(value), MESSAGES.text_invalid);
}

const dateField = z
  .string()
  .refine((value) => value === "" || DATE_RE.test(value), MESSAGES.date_invalid);

export function projectFormSchema(mode: "create" | "edit") {
  return z
    .object({
      name: z
        .string()
        .trim()
        .min(1, MESSAGES.name_required)
        .max(MAX_LENGTHS.name, MESSAGES.name_too_long)
        .refine((value) => !hasControlChars(value), MESSAGES.text_invalid),
      number: z
        .string()
        .trim()
        .max(MAX_LENGTHS.number, MESSAGES.number_too_long)
        .superRefine((value, ctx) => {
          if (value === "") {
            // Blank on create means "number it for me"; an existing number can't be cleared.
            if (mode === "edit")
              ctx.addIssue({ code: "custom", message: MESSAGES.number_required });
            return;
          }
          if (!NUMBER_RE.test(value)) {
            ctx.addIssue({ code: "custom", message: MESSAGES.number_invalid });
          }
        }),
      street: text(MAX_LENGTHS.street),
      city: text(MAX_LENGTHS.city),
      state: text(MAX_LENGTHS.state),
      postal_code: text(MAX_LENGTHS.postal_code),
      contract_type: z.enum(["", ...CONTRACT_TYPES] as const, {
        error: MESSAGES.contract_type_invalid,
      }),
      contract_value: z
        .string()
        .trim()
        .superRefine((value, ctx) => {
          if (value === "") return;
          const code = moneyInputError(value);
          if (code) ctx.addIssue({ code: "custom", message: MONEY_MESSAGES[code] });
        }),
      start_date: dateField,
      projected_completion_date: dateField,
    })
    .superRefine((values, ctx) => {
      const start = values.start_date;
      const end = values.projected_completion_date;
      // ISO dates compare correctly as strings.
      if (start && end && DATE_RE.test(start) && DATE_RE.test(end) && end < start) {
        ctx.addIssue({
          code: "custom",
          path: ["projected_completion_date"],
          message: MESSAGES.completion_before_start,
        });
      }
    });
}

export type ProjectFormValues = z.input<ReturnType<typeof projectFormSchema>>;
export type ProjectFormOutput = z.output<ReturnType<typeof projectFormSchema>>;
type FieldName = keyof ProjectFormValues;

/** Fields in screen order: the first one with an error gets focus. */
export const FIELD_ORDER: readonly FieldName[] = [
  "name",
  "number",
  "street",
  "city",
  "state",
  "postal_code",
  "contract_type",
  "contract_value",
  "start_date",
  "projected_completion_date",
];

export const EMPTY_FORM: ProjectFormValues = {
  name: "",
  number: "",
  street: "",
  city: "",
  state: "",
  postal_code: "",
  contract_type: "",
  contract_value: "",
  start_date: "",
  projected_completion_date: "",
};

export function formValuesFromProject(project: Project): ProjectFormValues {
  const money = contractValueOf(project);
  return {
    name: project.name,
    number: project.number,
    street: project.address.street ?? "",
    city: project.address.city ?? "",
    state: project.address.state ?? "",
    postal_code: project.address.postal_code ?? "",
    contract_type: project.contract_type ?? "",
    contract_value: money.visible ? (money.value ?? "") : "",
    start_date: project.start_date ?? "",
    projected_completion_date: project.projected_completion_date ?? "",
  };
}

const ADDRESS_FIELDS = ["street", "city", "state", "postal_code"] as const;

function orNull(value: string): string | null {
  return value === "" ? null : value;
}

function addressOf(values: ProjectFormOutput) {
  return {
    street: orNull(values.street),
    city: orNull(values.city),
    state: orNull(values.state),
    postal_code: orNull(values.postal_code),
  };
}

/**
 * The POST body. Blank optional fields are left out; the contract value is sent only when the
 * role may see money (AC9: the form hides it otherwise). The contract type isn't a financial
 * figure, so anyone who can create or edit a project may set it.
 */
export function createBody(values: ProjectFormOutput, canSeeMoney: boolean): ProjectCreateBody {
  const body: ProjectCreateBody = { name: values.name };
  if (values.number) body.number = values.number;
  if (ADDRESS_FIELDS.some((field) => values[field] !== "")) body.address = addressOf(values);
  if (values.contract_type) body.contract_type = values.contract_type;
  if (canSeeMoney && values.contract_value) body.contract_value = values.contract_value;
  if (values.start_date) body.start_date = values.start_date;
  if (values.projected_completion_date) {
    body.projected_completion_date = values.projected_completion_date;
  }
  return body;
}

/**
 * The PATCH body: only the fields the user changed (so an untouched contract value writes no
 * audit entry). A changed address part sends all four parts, because the API replaces the
 * whole address. Cleared optional fields are sent as null. `initial` is what the form opened
 * with; a field counts as changed when its trimmed value differs.
 */
export function updateBody(
  values: ProjectFormOutput,
  initial: ProjectFormValues,
  canSeeMoney: boolean,
): ProjectUpdateBody {
  const dirty = Object.fromEntries(
    FIELD_ORDER.map((field) => [field, values[field] !== initial[field].trim()]),
  ) as Record<FieldName, boolean>;
  const body: ProjectUpdateBody = {};
  if (dirty.name) body.name = values.name;
  if (dirty.number) body.number = values.number;
  if (ADDRESS_FIELDS.some((field) => dirty[field])) body.address = addressOf(values);
  if (dirty.contract_type) body.contract_type = values.contract_type || null;
  if (canSeeMoney && dirty.contract_value) body.contract_value = orNull(values.contract_value);
  if (dirty.start_date) body.start_date = orNull(values.start_date);
  if (dirty.projected_completion_date) {
    body.projected_completion_date = orNull(values.projected_completion_date);
  }
  return body;
}

const API_FIELD_TO_FORM: Record<string, FieldName> = {
  name: "name",
  number: "number",
  "address.street": "street",
  "address.city": "city",
  "address.state": "state",
  "address.postal_code": "postal_code",
  contract_type: "contract_type",
  contract_value: "contract_value",
  start_date: "start_date",
  projected_completion_date: "projected_completion_date",
};

/** Plain wording for a server field error, by code; never the raw validator text. */
export function serverFieldMessage(field: FieldName, code: string | undefined): string {
  if (field === "contract_value") return moneyMessage(code);
  if (code && code in MESSAGES) return MESSAGES[code as keyof typeof MESSAGES];
  if (code === "string_too_long") {
    const max = (MAX_LENGTHS as Partial<Record<FieldName, number>>)[field];
    return max ? tooLong(max) : MESSAGES.invalid;
  }
  if (field === "start_date" || field === "projected_completion_date") return MESSAGES.date_invalid;
  if (field === "contract_type") return MESSAGES.contract_type_invalid;
  return MESSAGES.invalid;
}

/**
 * Puts a 422's field errors (`body.number`, `body.address.city`, ...) on the form and focuses
 * the first one. Returns false when nothing could be mapped (the caller shows a form message).
 */
export function applyProjectServerErrors(
  form: UseFormReturn<ProjectFormValues, unknown, ProjectFormOutput>,
  err: unknown,
): boolean {
  if (!(err instanceof ApiError) || err.status !== 422) return false;
  const hit = new Set<FieldName>();
  for (const detail of errorDetails(err)) {
    const apiName = detail.field?.replace(/^body\./, "");
    const field = apiName ? API_FIELD_TO_FORM[apiName] : undefined;
    if (!field || hit.has(field)) continue;
    hit.add(field);
    form.setError(field, {
      type: "server",
      message: serverFieldMessage(field, detail.code),
    });
  }
  const first = FIELD_ORDER.find((field) => hit.has(field));
  if (first) form.setFocus(first);
  return hit.size > 0;
}
