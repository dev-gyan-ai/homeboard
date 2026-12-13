import { ChevronDownIcon, ChevronRightIcon, MoreVerticalIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import type { CostCode } from "./queries";
import { visibleRows, type TreeNode } from "./tree";

const MAX_INDENT_LEVELS = 5;

/** One indented column of 44 px rows; a tap on the chevron expands or collapses a branch. */
export function CostCodeTree({
  nodes,
  collapsed,
  forceExpanded,
  canManage,
  onToggle,
  onEdit,
  onAddChild,
  onArchive,
  onRestore,
}: {
  nodes: readonly TreeNode[];
  collapsed: ReadonlySet<string>;
  /** Ids a search opened; they stay open while searching. */
  forceExpanded: ReadonlySet<string>;
  canManage: boolean;
  onToggle: (id: string) => void;
  onEdit: (code: CostCode) => void;
  onAddChild: (code: CostCode) => void;
  onArchive: (code: CostCode) => void;
  onRestore: (code: CostCode) => void;
}) {
  const rows = visibleRows(nodes, (id) => forceExpanded.has(id) || !collapsed.has(id));
  return (
    <ul aria-label="Cost codes" className="divide-y rounded-lg border">
      {rows.map((node) => {
        const { code } = node;
        const hasChildren = node.children.length > 0;
        const open = hasChildren && (forceExpanded.has(code.id) || !collapsed.has(code.id));
        const level = Math.min(code.depth - 1, MAX_INDENT_LEVELS - 1);
        return (
          <li
            key={code.id}
            className={cn("flex min-h-11 items-center gap-1 pr-1", code.archived && "bg-muted/40")}
            style={{ paddingLeft: `${String(level)}rem` }}
          >
            {hasChildren ? (
              <button
                type="button"
                aria-expanded={open}
                aria-label={`${open ? "Collapse" : "Expand"} ${code.code} ${code.name}`}
                onClick={() => {
                  onToggle(code.id);
                }}
                className="inline-flex size-11 shrink-0 items-center justify-center rounded-md hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
              >
                {open ? (
                  <ChevronDownIcon aria-hidden="true" className="size-4" />
                ) : (
                  <ChevronRightIcon aria-hidden="true" className="size-4" />
                )}
              </button>
            ) : (
              <span aria-hidden="true" className="size-11 shrink-0" />
            )}
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 py-1">
              <span className="font-mono text-sm font-medium [overflow-wrap:anywhere]">
                {code.code}
              </span>
              <span
                className={cn(
                  "min-w-0 text-sm [overflow-wrap:anywhere]",
                  code.archived && "text-muted-foreground",
                )}
              >
                {code.name}
              </span>
              {code.archived ? <Badge variant="secondary">Archived</Badge> : null}
            </div>
            {canManage ? (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <button
                    type="button"
                    aria-label={`Actions for ${code.code} ${code.name}`}
                    className="inline-flex size-11 shrink-0 items-center justify-center rounded-md hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
                  >
                    <MoreVerticalIcon aria-hidden="true" className="size-4" />
                  </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  {code.archived ? (
                    <DropdownMenuItem
                      onSelect={() => {
                        onRestore(code);
                      }}
                    >
                      Restore
                    </DropdownMenuItem>
                  ) : (
                    <>
                      <DropdownMenuItem
                        onSelect={() => {
                          onEdit(code);
                        }}
                      >
                        Edit
                      </DropdownMenuItem>
                      <DropdownMenuItem
                        onSelect={() => {
                          onAddChild(code);
                        }}
                      >
                        Add sub-code
                      </DropdownMenuItem>
                      <DropdownMenuItem
                        onSelect={() => {
                          onArchive(code);
                        }}
                      >
                        Archive
                      </DropdownMenuItem>
                    </>
                  )}
                </DropdownMenuContent>
              </DropdownMenu>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
