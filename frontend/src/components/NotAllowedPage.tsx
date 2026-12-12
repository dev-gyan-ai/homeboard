import { Link } from "@tanstack/react-router";
import { buttonVariants } from "@/components/ui/button";

/** Shown inside the shell when the user's role can't open a page (S1-001 AC2). */
export function NotAllowedPage() {
  return (
    <div className="flex max-w-md flex-col items-start gap-4">
      <h1 className="text-2xl font-semibold">You don&apos;t have access to this page</h1>
      <p className="text-muted-foreground">
        Your role in this company doesn&apos;t include this area. Ask the company owner if you need
        it.
      </p>
      <Link to="/" className={buttonVariants()}>
        Go to the dashboard
      </Link>
    </div>
  );
}
