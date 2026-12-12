import { createContext, useContext } from "react";

export type PickSource = "files" | "camera" | "library";

/** Opens one of the Files tab's file inputs (rendered once by `UploadInputs`). */
export const UploadPickerContext = createContext<((source: PickSource) => void) | null>(null);

export function useUploadPicker(): (source: PickSource) => void {
  const pick = useContext(UploadPickerContext);
  if (!pick) throw new Error("useUploadPicker must be used inside UploadInputs.");
  return pick;
}
