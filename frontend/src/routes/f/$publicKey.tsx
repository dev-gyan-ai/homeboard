import { createFileRoute } from "@tanstack/react-router";
import { PublicLeadFormPage } from "@/features/public-lead-form/PublicLeadForm";

// The hosted public lead form (S1-006). Deliberately outside `_builder` and every auth guard: no
// shell, no login, no cookies, and no links into the builder app (the page may be framed by
// another site, see the `/f/(.*)` entry in vercel.json).
export const Route = createFileRoute("/f/$publicKey")({
  component: PublicLeadFormRoute,
});

function PublicLeadFormRoute() {
  const { publicKey } = Route.useParams();
  return (
    <main className="mx-auto w-full max-w-lg px-4 py-8">
      <PublicLeadFormPage publicKey={publicKey} />
    </main>
  );
}
