import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { STATUS_LABELS, type ProjectStatus } from "./options";

// Text and background pairs that keep at least 4.5:1 contrast (WCAG 2.1 AA).
const STATUS_CLASSES: Record<ProjectStatus, string> = {
  pre_construction: "border-sky-300 bg-sky-50 text-sky-900",
  in_progress: "border-emerald-300 bg-emerald-50 text-emerald-900",
  warranty: "border-amber-300 bg-amber-50 text-amber-900",
  closed: "border-border bg-muted text-foreground",
};

/** The project's status as a label; colour is never the only signal (the word is always shown). */
export function ProjectStatusBadge({
  status,
  className,
}: {
  status: ProjectStatus;
  className?: string;
}) {
  return (
    <Badge variant="outline" className={cn(STATUS_CLASSES[status], className)}>
      {STATUS_LABELS[status]}
    </Badge>
  );
}
