import { z } from "zod";
import { passwordSchema } from "@/features/auth/schemas";

// Same password rules and messages as sign-up and the backend (S0-006 AC2).
export const setPasswordSchema = z.object({
  currentPassword: z.string(),
  newPassword: passwordSchema,
});

export const changePasswordSchema = z.object({
  currentPassword: z.string().min(1, "Enter your current password."),
  newPassword: passwordSchema,
});

export type PasswordValues = z.infer<typeof changePasswordSchema>;
