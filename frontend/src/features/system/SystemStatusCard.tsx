import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useHealth } from "./useHealth";

export function SystemStatusCard() {
  const { data, error, isPending, refetch } = useHealth();

  async function retry() {
    const result = await refetch();
    if (result.isError) toast.error("Still can't reach the API");
  }

  let body;
  if (isPending) {
    body = <p>Checking…</p>;
  } else if (data?.status === "ok") {
    body = (
      <div>
        <p className="font-medium">Connected</p>
        <p className="text-sm text-muted-foreground">API v{data.version}</p>
      </div>
    );
  } else {
    // A 503 means the API answered but its database is down; anything else is unreachable.
    const dbDown = error instanceof ApiError && error.status === 503;
    body = (
      <div className="flex flex-col items-start gap-3">
        <p>{dbDown ? "API is up but the database is unavailable" : "Can't reach the API"}</p>
        <Button
          variant="outline"
          onClick={() => {
            void retry();
          }}
        >
          Retry
        </Button>
      </div>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>System status</CardTitle>
      </CardHeader>
      <CardContent>
        <div role="status" aria-live="polite">
          {body}
        </div>
      </CardContent>
    </Card>
  );
}
