import { useState, type KeyboardEvent, type ReactNode } from "react";
import { MoreVerticalIcon } from "lucide-react";
import { ApiError } from "@/api/errors";
import { MoneyInput } from "@/components/inputs/MoneyInput";
import { PercentInput } from "@/components/inputs/PercentInput";
import { QuantityInput } from "@/components/inputs/QuantityInput";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { CostCodePicker } from "@/features/catalog/cost-codes/CostCodePicker";
import { formatMoney } from "@/lib/money";
import { formatPercent, formatQuantity } from "@/lib/numbers";
import type { SheetActions } from "./actions";
import { sheetErrorMessage, sheetFieldErrors } from "./errors";
import {
  descriptionError,
  markupError,
  quantityError,
  unitCostError,
  unitError,
} from "./lineFields";
import { LineOptionsSlot } from "./slots/LineOptionsSlot";
import type { LinePatch, SheetGroup, SheetLine } from "./types";

type FieldName = "description" | "quantity" | "unit" | "unitCost" | "markup";

const API_FIELD: Record<string, FieldName> = {
  description: "description",
  quantity: "quantity",
  unit: "unit",
  unit_cost: "unitCost",
  markup_pct: "markup",
};

export type LineItemProps = {
  line: SheetLine;
  groups: readonly SheetGroup[];
  /** Lines of the same group shown in the same list, for Move up and Move down. */
  siblings: readonly SheetLine[];
  /** How many lines each group holds (to move a line to the end of another group). */
  groupSizes: ReadonlyMap<string, number>;
  editable: boolean;
  actions: SheetActions;
  /** Shown above the description in the Optional and Alternates lists. */
  groupName?: string | undefined;
  extra?: ReactNode;
};

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex min-w-0 flex-col">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="tabular-nums">{formatMoney(value)}</span>
    </div>
  );
}

/**
 * One estimate line. Below `md` it is a card (quantity first, so a thumb can change it); from
 * `md` the fields sit side by side. Each field saves when it loses focus or on Enter, only if
 * it is valid and changed; the server answers with the recomputed sheet. Read-only when
 * `editable` is false.
 */
export function LineItem({
  line,
  groups,
  siblings,
  groupSizes,
  editable,
  actions,
  groupName,
  extra,
}: LineItemProps) {
  const [drafts, setDrafts] = useState<Partial<Record<FieldName, string | undefined>>>({});
  const [errors, setErrors] = useState<Partial<Record<FieldName, string | undefined>>>({});
  const [lineError, setLineError] = useState<string | null>(null);
  const [saving] = useState(() => new Set<string>());

  const server: Record<FieldName, string> = {
    description: line.description,
    quantity: line.quantity,
    unit: line.unit,
    unitCost: line.unit_cost,
    markup: line.markup_pct ?? "",
  };
  const value = (field: FieldName) => drafts[field] ?? server[field];
  const setDraft = (field: FieldName, next: string) => {
    setDrafts((current) => ({ ...current, [field]: next }));
  };
  const clear = (field: FieldName) => {
    setDrafts((current) => ({ ...current, [field]: undefined }));
    setErrors((current) => ({ ...current, [field]: undefined }));
  };

  /**
   * After a stale or locked save the typed values were never saved: drop them so the fields show
   * the server's values. A stale save is already announced by the toast, so no inline text.
   */
  function dropUnsaved(err: unknown): boolean {
    if (!(err instanceof ApiError)) return false;
    if (err.code !== "estimate_stale" && err.code !== "estimate_locked") return false;
    setDrafts({});
    setErrors({});
    if (err.code === "estimate_locked") setLineError(sheetErrorMessage(err));
    return true;
  }

  async function send(patch: LinePatch, field?: FieldName) {
    setLineError(null);
    try {
      await actions.updateLine(line.id, patch);
      if (field) clear(field);
    } catch (err) {
      if (dropUnsaved(err)) return;
      const fields = sheetFieldErrors(err);
      const mapped: Partial<Record<FieldName, string>> = {};
      for (const [apiName, message] of Object.entries(fields)) {
        const name = API_FIELD[apiName];
        if (name) mapped[name] = message;
      }
      if (Object.keys(mapped).length > 0) setErrors((current) => ({ ...current, ...mapped }));
      else setLineError(sheetErrorMessage(err));
    }
  }

  async function commit(field: FieldName) {
    const draft = drafts[field];
    if (draft === undefined || saving.has(field)) return;
    const text = draft.trim();
    const check = {
      description: descriptionError,
      quantity: quantityError,
      unit: unitError,
      unitCost: unitCostError,
      markup: markupError,
    }[field](text);
    if (check) {
      setErrors((current) => ({ ...current, [field]: check }));
      return;
    }
    if (text === server[field] || (field === "markup" && text === "" && line.markup_pct === null)) {
      clear(field);
      return;
    }
    const patch: LinePatch =
      field === "description"
        ? { description: text }
        : field === "quantity"
          ? { quantity: text }
          : field === "unit"
            ? { unit: text }
            : field === "unitCost"
              ? { unit_cost: text }
              : { markup_pct: text === "" ? null : text };
    saving.add(field);
    try {
      await send(patch, field);
    } finally {
      saving.delete(field);
    }
  }

  const onEnter = (field: FieldName) => (event: KeyboardEvent) => {
    if (event.key === "Enter") {
      event.preventDefault();
      void commit(field);
    }
  };
  const blurCommit = (field: FieldName) => () => {
    void commit(field);
  };

  const index = siblings.findIndex((item) => item.id === line.id);
  const previous = index > 0 ? siblings[index - 1] : undefined;
  const next = index >= 0 ? siblings[index + 1] : undefined;
  const otherGroups = groups.filter((group) => group.id !== line.group_id);

  async function run(task: () => Promise<void>) {
    setLineError(null);
    try {
      await task();
    } catch (err) {
      if (!dropUnsaved(err)) setLineError(sheetErrorMessage(err));
    }
  }

  const heading = (
    <div className="flex min-w-0 flex-col gap-0.5">
      {groupName ? <span className="text-xs text-muted-foreground">{groupName}</span> : null}
      <div className="flex flex-wrap items-center gap-2">
        {line.line_type !== "standard" ? (
          <Badge variant="outline" className="capitalize">
            {line.line_type}
          </Badge>
        ) : null}
        {!line.counted ? (
          <span className="text-xs text-muted-foreground">Not counted in totals</span>
        ) : null}
      </div>
    </div>
  );

  const figures = (
    <div className="grid grid-cols-3 gap-2 text-sm md:col-span-2">
      <Figure label="Cost" value={line.cost} />
      <Figure label="Markup" value={line.markup} />
      <div className="flex min-w-0 flex-col font-semibold">
        <span className="text-xs font-normal text-muted-foreground">Price</span>
        <span className="tabular-nums">{formatMoney(line.price)}</span>
      </div>
    </div>
  );

  if (!editable) {
    return (
      <li
        role="group"
        aria-label={`Line: ${line.description}`}
        className="flex min-w-0 flex-col gap-2 rounded-lg border p-3"
      >
        {heading}
        <p className="font-medium [overflow-wrap:anywhere]">{line.description}</p>
        <p className="text-sm text-muted-foreground [overflow-wrap:anywhere]">
          {`${formatQuantity(line.quantity)} ${line.unit} × ${formatMoney(line.unit_cost)}`}
          {line.cost_code ? ` · ${line.cost_code.code} ${line.cost_code.name}` : ""}
        </p>
        {line.cost_code?.archived ? <CostCodeArchivedNote /> : null}
        <p className="text-sm text-muted-foreground">
          {line.is_custom_markup
            ? `Custom markup ${formatPercent(line.markup_pct_applied)}`
            : `Markup ${formatPercent(line.markup_pct_applied)} (global)`}
        </p>
        {figures}
        <LineOptionsSlot line={line} editable={false} onChange={() => undefined} />
        {extra}
      </li>
    );
  }

  const inputId = `line-${line.id}`;
  return (
    <li
      role="group"
      aria-label={`Line: ${line.description}`}
      className="flex min-w-0 flex-col gap-3 rounded-lg border p-3"
    >
      <div className="flex items-start justify-between gap-2">
        {heading}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="size-11 shrink-0"
              aria-label={`Line actions for ${line.description}`}
            >
              <MoreVerticalIcon aria-hidden="true" className="size-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem
              className="min-h-11"
              onSelect={() => {
                void run(() => actions.duplicateLine(line.id));
              }}
            >
              Duplicate
            </DropdownMenuItem>
            <DropdownMenuItem
              className="min-h-11"
              disabled={!previous}
              onSelect={() => {
                if (previous)
                  void run(() => actions.moveLine(line.id, line.group_id, previous.position));
              }}
            >
              Move up
            </DropdownMenuItem>
            <DropdownMenuItem
              className="min-h-11"
              disabled={!next}
              onSelect={() => {
                if (next) void run(() => actions.moveLine(line.id, line.group_id, next.position));
              }}
            >
              Move down
            </DropdownMenuItem>
            {otherGroups.length > 0 ? (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuLabel>Move to group</DropdownMenuLabel>
                {otherGroups.map((group) => (
                  <DropdownMenuItem
                    key={group.id}
                    className="min-h-11"
                    onSelect={() => {
                      void run(() =>
                        actions.moveLine(line.id, group.id, groupSizes.get(group.id) ?? 0),
                      );
                    }}
                  >
                    {group.name}
                  </DropdownMenuItem>
                ))}
              </>
            ) : null}
            <DropdownMenuSeparator />
            <DropdownMenuItem
              className="min-h-11 text-destructive"
              onSelect={() => {
                void run(() => actions.deleteLine(line.id));
              }}
            >
              Delete
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
        <div
          className="col-span-2 flex min-w-0 flex-col gap-1.5 md:col-span-2"
          onBlur={blurCommit("description")}
          onKeyDown={onEnter("description")}
        >
          <Label htmlFor={`${inputId}-description`}>Description</Label>
          <Input
            id={`${inputId}-description`}
            value={value("description")}
            maxLength={300}
            autoComplete="off"
            aria-invalid={errors.description ? true : undefined}
            onChange={(event) => {
              setDraft("description", event.target.value);
            }}
          />
          {errors.description ? (
            <p role="alert" className="text-sm text-destructive">
              {errors.description}
            </p>
          ) : null}
        </div>
        <div onBlur={blurCommit("quantity")} onKeyDown={onEnter("quantity")}>
          <QuantityInput
            id={`${inputId}-quantity`}
            label="Quantity"
            value={value("quantity")}
            error={errors.quantity}
            onChange={(next) => {
              setDraft("quantity", next);
            }}
          />
        </div>
        <div
          className="flex min-w-0 flex-col gap-1.5"
          onBlur={blurCommit("unit")}
          onKeyDown={onEnter("unit")}
        >
          <Label htmlFor={`${inputId}-unit`}>Unit</Label>
          <Input
            id={`${inputId}-unit`}
            value={value("unit")}
            maxLength={20}
            autoComplete="off"
            aria-invalid={errors.unit ? true : undefined}
            onChange={(event) => {
              setDraft("unit", event.target.value);
            }}
          />
          {errors.unit ? (
            <p role="alert" className="text-sm text-destructive">
              {errors.unit}
            </p>
          ) : null}
        </div>
        <div onBlur={blurCommit("unitCost")} onKeyDown={onEnter("unitCost")}>
          <MoneyInput
            id={`${inputId}-unit-cost`}
            label="Unit cost"
            value={value("unitCost")}
            error={errors.unitCost}
            onChange={(next) => {
              setDraft("unitCost", next);
            }}
          />
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <div onBlur={blurCommit("markup")} onKeyDown={onEnter("markup")}>
            <PercentInput
              id={`${inputId}-markup`}
              label="Markup"
              value={value("markup")}
              error={errors.markup}
              onChange={(next) => {
                setDraft("markup", next);
              }}
            />
          </div>
          <div className="flex min-h-6 flex-wrap items-center gap-2 text-xs text-muted-foreground">
            {line.is_custom_markup ? (
              <>
                <Badge variant="secondary">Custom</Badge>
                <Button
                  type="button"
                  variant="outline"
                  className="min-h-11"
                  onClick={() => {
                    void send({ markup_pct: null }, "markup");
                  }}
                >
                  Use global
                </Button>
              </>
            ) : (
              <span>{`Global ${formatPercent(line.markup_pct_applied)}`}</span>
            )}
          </div>
        </div>
        <div className="col-span-2 min-w-0 md:col-span-2">
          <CostCodePicker
            label="Cost code"
            value={line.cost_code?.id ?? null}
            onChange={(id) => {
              if (id !== null && id !== line.cost_code?.id) void send({ cost_code_id: id });
            }}
          />
          {line.cost_code?.archived ? <CostCodeArchivedNote /> : null}
        </div>
      </div>

      {figures}
      <LineOptionsSlot
        line={line}
        editable
        onChange={(patch) => {
          void send(patch);
        }}
      />
      {extra}
      {lineError ? (
        <p role="alert" className="text-sm text-destructive">
          {lineError}
        </p>
      ) : null}
    </li>
  );
}

/** The line keeps its archived cost code but asks the user to fix it (S2-010 AC4). */
function CostCodeArchivedNote() {
  return (
    <p className="text-sm font-medium text-amber-700 dark:text-amber-400">
      Cost code archived. Choose an active one.
    </p>
  );
}
