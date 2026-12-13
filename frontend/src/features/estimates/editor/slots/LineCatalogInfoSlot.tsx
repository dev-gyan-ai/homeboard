import type { ReactNode } from "react";
import type { SheetLine } from "../../sheet/types";

/** Catalog details on a line slot (S2-001 stub, filled by S2-007). */
export const LineCatalogInfoSlot: (props: {
  estimateId: string;
  line: SheetLine;
  editable: boolean;
}) => ReactNode = () => null;
