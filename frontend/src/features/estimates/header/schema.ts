import { z } from "zod";
import { percentInputSchema } from "@/lib/numbers";

export const ESTIMATE_NAME_MAX = 120;

export const estimateHeaderSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, "Enter a name for this estimate")
    .max(ESTIMATE_NAME_MAX, `Use at most ${String(ESTIMATE_NAME_MAX)} characters`),
  globalMarkupPct: percentInputSchema.min(1, "Enter a percent like 12.50"),
});
export type EstimateHeaderValues = z.infer<typeof estimateHeaderSchema>;
