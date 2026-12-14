import type { SheetLine } from "./types";

export type PartitionedLines = {
  /** Standard and allowance lines by group id, in sheet order. */
  byGroup: Map<string, SheetLine[]>;
  optional: SheetLine[];
  alternates: SheetLine[];
};

export function partitionLines(lines: readonly SheetLine[]): PartitionedLines {
  const byGroup = new Map<string, SheetLine[]>();
  const optional: SheetLine[] = [];
  const alternates: SheetLine[] = [];
  for (const line of lines) {
    if (line.line_type === "optional") optional.push(line);
    else if (line.line_type === "alternate") alternates.push(line);
    else {
      const list = byGroup.get(line.group_id);
      if (list) list.push(line);
      else byGroup.set(line.group_id, [line]);
    }
  }
  return { byGroup, optional, alternates };
}
