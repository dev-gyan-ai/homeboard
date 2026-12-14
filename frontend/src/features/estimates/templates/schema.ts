import { z } from "zod";
import { percentInputSchema } from "@/lib/numbers";

export const TEMPLATE_NAME_MAX = 120;
export const TEMPLATE_DESCRIPTION_MAX = 500;

const name = z
  .string()
  .trim()
  .min(1, "Enter a name for this template")
  .max(TEMPLATE_NAME_MAX, `Use at most ${String(TEMPLATE_NAME_MAX)} characters`);

const description = z
  .string()
  .trim()
  .max(TEMPLATE_DESCRIPTION_MAX, `Use at most ${String(TEMPLATE_DESCRIPTION_MAX)} characters`);

/** Save as template: a name and an optional description (AC1). */
export const saveTemplateSchema = z.object({ name, description });
export type SaveTemplateValues = z.infer<typeof saveTemplateSchema>;

/** Template header: name, description and the global markup (AC2, AC5). */
export const templateHeaderSchema = z.object({
  name,
  description,
  globalMarkupPct: percentInputSchema.min(1, "Enter a percent like 12.50"),
});
export type TemplateHeaderValues = z.infer<typeof templateHeaderSchema>;

/** The name of the estimate to create from a template. */
export const startNameSchema = name;
