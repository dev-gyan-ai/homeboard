import { createFileRoute } from "@tanstack/react-router";
import { CompanySettingsPage } from "@/features/orgs/CompanySettingsPage";

export const Route = createFileRoute("/_builder/settings/company")({
  component: CompanySettingsPage,
});
