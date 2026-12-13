import { ApiError, errorDetails } from "@/api/errors";
import { MONEY_MESSAGES, moneyMessage } from "@/lib/money";
import { NUMBER_MESSAGES } from "@/lib/numbers";

export type ItemFormField =
  "name" | "costCodeId" | "costType" | "unit" | "unitCost" | "defaultMarkupPct";

export const DUPLICATE_ITEM_MESSAGE = "An item with this name already exists under this cost code.";
export const CODE_ARCHIVED_MESSAGE = "That cost code is archived. Pick an active one.";
export const RESTORE_DUPLICATE_MESSAGE =
  "An active item with this name already exists under this cost code, so it can't be restored.";

const FIELD_MAP: Record<string, ItemFormField> = {
  "body.name": "name",
  "body.cost_code_id": "costCodeId",
  "body.cost_type": "costType",
  "body.unit": "unit",
  "body.unit_cost": "unitCost",
  "body.default_markup_pct": "defaultMarkupPct",
};

const FIELD_FALLBACK: Record<ItemFormField, string> = {
  name: "Check the name (1 to 160 characters).",
  costCodeId: "Pick a cost code.",
  costType: "Pick a cost type.",
  unit: "Check the unit (1 to 20 characters).",
  unitCost: MONEY_MESSAGES.money_invalid,
  defaultMarkupPct: NUMBER_MESSAGES.percent_invalid,
};

/** Plain wording for a failed save: which field it belongs to (if any) and what to tell the user. */
export function itemSaveError(err: unknown): { field: ItemFormField | null; message: string } {
  if (err instanceof ApiError) {
    if (err.code === "duplicate_item") return { field: "name", message: DUPLICATE_ITEM_MESSAGE };
    if (err.code === "cost_code_archived") {
      return { field: "costCodeId", message: CODE_ARCHIVED_MESSAGE };
    }
    if (err.status === 404) {
      return { field: "costCodeId", message: "That cost code no longer exists. Pick another." };
    }
    if (err.status === 403) {
      return { field: null, message: "You don't have permission to change catalog items." };
    }
    if (err.status === 422) {
      for (const detail of errorDetails(err)) {
        const field = detail.field ? FIELD_MAP[detail.field] : undefined;
        if (!field) continue;
        if (detail.code === "duplicate_item") {
          return { field, message: DUPLICATE_ITEM_MESSAGE };
        }
        if (detail.code === "cost_code_archived") {
          return { field, message: CODE_ARCHIVED_MESSAGE };
        }
        if (field === "unitCost") return { field, message: moneyMessage(detail.code) };
        if (field === "defaultMarkupPct") {
          const known =
            detail.code && Object.hasOwn(NUMBER_MESSAGES, detail.code)
              ? NUMBER_MESSAGES[detail.code as keyof typeof NUMBER_MESSAGES]
              : NUMBER_MESSAGES.percent_invalid;
          return { field, message: known };
        }
        return { field, message: FIELD_FALLBACK[field] };
      }
    }
  }
  return { field: null, message: "We couldn't save this item. Please try again." };
}

export function restoreItemError(err: unknown): string {
  if (err instanceof ApiError && err.code === "duplicate_item") return RESTORE_DUPLICATE_MESSAGE;
  return "We couldn't restore this item. Please try again.";
}
