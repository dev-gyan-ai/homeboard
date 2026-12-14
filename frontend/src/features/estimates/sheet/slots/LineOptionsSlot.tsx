import type { ReactNode } from "react";
import type { LinePatch, SheetLine } from "../types";

/** Line options slot on the estimate sheet (S2-001 stub, filled by S2-008): type, optional, taxable flags. */
export const LineOptionsSlot: (props: {
  line: SheetLine;
  editable: boolean;
  onChange: (patch: LinePatch) => void;
}) => ReactNode = () => null;
