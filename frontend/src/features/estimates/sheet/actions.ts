import type { LineDraft, LinePatch } from "./types";

/**
 * Everything the sheet editor can do. Estimates implement it in `useEstimateSheetActions`;
 * templates (S2-010) implement the same interface against their own endpoints. Each method
 * resolves when the server accepted the change and rejects with an `ApiError` otherwise.
 */
export interface SheetActions {
  addGroup(input: { name?: string | undefined; costCodeId?: string | undefined }): Promise<void>;
  renameGroup(id: string, name: string): Promise<void>;
  deleteGroup(id: string): Promise<void>;
  reorderGroups(ids: string[]): Promise<void>;
  addLine(input: LineDraft): Promise<void>;
  updateLine(id: string, patch: LinePatch): Promise<void>;
  deleteLine(id: string): Promise<void>;
  duplicateLine(id: string): Promise<void>;
  moveLine(id: string, groupId: string, position: number): Promise<void>;
  setGlobalMarkup(value: string): Promise<void>;
  setTaxRate(value: string): Promise<void>;
}
