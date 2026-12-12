import { useRouteContext } from "@tanstack/react-router";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useCurrentOrg, usePermission } from "./hooks";
import { PERM } from "./perms";
import { TimeZoneForm } from "./TimeZoneForm";
import { timeZoneLabel } from "./timezones";

/**
 * "Company" settings (S1-001 AC11). Every builder user can see the organization's time zone;
 * only a role with `org.manage` (the Owner by default) can change it. The server enforces this.
 */
export function CompanySettingsPage() {
  const { current: loaded } = useRouteContext({ from: "/_builder" });
  const org = useCurrentOrg().data ?? loaded;
  const canManage = usePermission(PERM.ORG_MANAGE);

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <h1 className="text-2xl font-semibold">Company</h1>
      <Card>
        <CardHeader>
          <CardTitle>{org.name}</CardTitle>
          <CardDescription>Company details shared by your whole team.</CardDescription>
        </CardHeader>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Time zone</CardTitle>
          <CardDescription>
            Used for &ldquo;today&rdquo;, due dates and day counts across the app.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {canManage ? (
            <TimeZoneForm orgId={org.id} current={org.timezone} />
          ) : (
            <dl className="flex flex-col gap-1">
              <dt className="text-sm text-muted-foreground">Current time zone</dt>
              <dd className="font-medium break-words">{timeZoneLabel(org.timezone)}</dd>
              <dd className="text-sm text-muted-foreground">
                Only the company owner can change this.
              </dd>
            </dl>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
