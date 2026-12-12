import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { useResendVerification } from "./hooks";
import { meQuery } from "./meQuery";

export function EmailVerificationBanner() {
  const { data: me } = useQuery(meQuery);
  const resend = useResendVerification();
  if (!me || me.user.email_verified) return null;

  const onResend = () => {
    resend.mutate(undefined, {
      onSuccess: () => {
        toast.success("Verification email sent. Check your inbox.");
      },
      onError: (err) => {
        if (err instanceof ApiError && err.status === 429) {
          const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
          toast.error(
            `Too many requests. Try again in ${String(minutes)} ${minutes === 1 ? "minute" : "minutes"}.`,
          );
        } else {
          toast.error("Couldn't send the email. Please try again.");
        }
      },
    });
  };

  return (
    <div
      role="region"
      aria-label="Email verification"
      className="flex flex-wrap items-center gap-2 border-b bg-accent px-4 py-2 text-sm"
    >
      <span>Please verify your email.</span>
      <Button
        type="button"
        variant="outline"
        className="ml-auto"
        onClick={onResend}
        disabled={resend.isPending}
      >
        {resend.isPending ? "Sending…" : "Resend"}
      </Button>
    </div>
  );
}
