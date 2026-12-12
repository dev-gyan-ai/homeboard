import { cn } from "@/lib/utils";
import { mailtoHref } from "./mailto";

const linkClass =
  "inline-flex min-h-11 max-w-full items-center break-all text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";

/** Tap-to-call (S1-002 AC9): a 44 px target. */
export function PhoneLink({ phone, className }: { phone: string; className?: string }) {
  return (
    <a
      href={`tel:${encodeURIComponent(phone.replace(/[^0-9+]/g, ""))}`}
      className={cn(linkClass, className)}
    >
      {phone}
    </a>
  );
}

/** Tap-to-email (S1-002 AC9): a 44 px target. */
export function EmailLink({ email, className }: { email: string; className?: string }) {
  return (
    <a href={mailtoHref(email)} className={cn(linkClass, className)}>
      {email}
    </a>
  );
}
