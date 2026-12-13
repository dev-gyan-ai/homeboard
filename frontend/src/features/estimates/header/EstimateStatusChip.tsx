import { Badge } from "@/components/ui/badge";
import { ESTIMATE_STATUS_LABELS } from "./status";
import type { EstimateStatus } from "./queries";

export function EstimateStatusChip({ status }: { status: EstimateStatus }) {
  return (
    <Badge variant={status === "draft" ? "secondary" : "outline"}>
      {ESTIMATE_STATUS_LABELS[status]}
    </Badge>
  );
}
