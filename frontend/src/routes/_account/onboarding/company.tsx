import { createFileRoute, useRouter } from "@tanstack/react-router";
import { CreateCompanyForm } from "@/features/orgs/CreateCompanyForm";

export const Route = createFileRoute("/_account/onboarding/company")({
  component: CreateCompanyPage,
});

function CreateCompanyPage() {
  const router = useRouter();
  return (
    <CreateCompanyForm
      onSuccess={() => {
        void router.navigate({ to: "/", replace: true });
      }}
    />
  );
}
