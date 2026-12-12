import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { applyServerErrors, formErrorMessage } from "@/features/auth/serverErrors";
import { useSetPassword } from "@/features/auth/signInMethods";
import { TextField } from "@/features/auth/TextField";
import { changePasswordSchema, setPasswordSchema, type PasswordValues } from "./schemas";

/**
 * Set a password (account with only social sign-in) or change it (current password required).
 * Remount with `key={String(hasPassword)}` so the form follows the mode.
 */
export function PasswordSection({ hasPassword }: { hasPassword: boolean }) {
  const setPassword = useSetPassword();
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<PasswordValues>({
    resolver: zodResolver(hasPassword ? changePasswordSchema : setPasswordSchema),
    defaultValues: { currentPassword: "", newPassword: "" },
  });
  const { errors } = form.formState;

  const submit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await setPassword.mutateAsync(
        hasPassword
          ? { current_password: values.currentPassword, new_password: values.newPassword }
          : { new_password: values.newPassword },
      );
      form.reset();
      toast.success(
        hasPassword
          ? "Password changed. Your other devices were signed out."
          : "Password set. You can now sign in with your email and password.",
      );
    } catch (err) {
      if (err instanceof ApiError && err.code === "current_password_incorrect") {
        form.setError("currentPassword", {
          type: "server",
          message: "Current password is incorrect.",
        });
        form.setFocus("currentPassword");
      } else if (
        !applyServerErrors(form, err, {
          current_password: "currentPassword",
          new_password: "newPassword",
        })
      ) {
        setFormError(formErrorMessage(err));
      }
    }
  });

  const title = hasPassword ? "Change password" : "Set a password";
  return (
    <Card>
      <CardHeader>
        <h2 className="leading-none font-semibold">{title}</h2>
        <CardDescription>
          {hasPassword
            ? "Changing your password signs you out on your other devices."
            : "Add a password so you can also sign in with your email."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          onSubmit={(e) => void submit(e)}
          noValidate
          aria-label={title}
          className="flex flex-col gap-4"
        >
          {formError ? (
            <Alert variant="destructive">
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          ) : null}
          {hasPassword ? (
            <TextField
              id="current-password"
              label="Current password"
              type="password"
              autoComplete="current-password"
              error={errors.currentPassword?.message}
              {...form.register("currentPassword")}
            />
          ) : null}
          <TextField
            id="new-password"
            label="New password"
            type="password"
            autoComplete="new-password"
            hint="At least 10 characters."
            error={errors.newPassword?.message}
            {...form.register("newPassword")}
          />
          <Button type="submit" className="w-full sm:w-auto" disabled={setPassword.isPending}>
            {setPassword.isPending ? "Saving…" : hasPassword ? "Change password" : "Set password"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
