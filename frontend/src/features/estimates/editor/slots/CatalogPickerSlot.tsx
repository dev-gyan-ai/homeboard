import type { ReactNode } from "react";
import type { SheetGroup } from "../../sheet/types";

/** Add from catalog slot in the sheet toolbar (S2-001 stub, filled by S2-007). */
export const CatalogPickerSlot: (props: {
  estimateId: string;
  groups: SheetGroup[];
  editable: boolean;
}) => ReactNode = () => null;
