import { useEffect, useId, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useRouteContext, Link } from "@tanstack/react-router";
import { QuantityInput } from "@/components/inputs/QuantityInput";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  COST_TYPES,
  COST_TYPE_LABELS,
  isCostType,
  type CostType,
} from "@/features/catalog/items/costTypes";
import { EMPTY_FILTERS, itemsInfiniteQuery } from "@/features/catalog/items/queries";
import { LoadStarterSetSlot } from "@/features/seeding/LoadStarterSetSlot";
import { formatMoney } from "@/lib/money";
import { quantityInputError } from "@/lib/numbers";

const SEARCH_DEBOUNCE_MS = 250;
const MAX_ITEMS = 50;
const NEW_GROUP = "__new__";
const DEFAULT_ERROR = "We couldn't add those items. Please try again.";

export type CatalogSelection = {
  groupId: string | null;
  newGroupName: string | null;
  items: ReadonlyArray<{ catalogItemId: string; quantity: string }>;
};

export type CatalogPickerSheetProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  groups: ReadonlyArray<{ id: string; name: string }>;
  allowNewGroup?: boolean;
  confirmLabel?: (count: number) => string;
  onConfirm: (selection: CatalogSelection) => Promise<void>;
  /** Plain wording for a rejected `onConfirm`; defaults to a generic message. */
  errorMessage?: (err: unknown) => string;
};

const selectClass =
  "h-11 w-full rounded-md border border-input bg-transparent px-3 text-base shadow-xs md:text-sm";

/**
 * Search the active catalog and pick one or several items, each with a quantity (a string).
 * The sheet never computes prices; the caller posts the selection and the server copies the
 * item values. If `onConfirm` rejects the sheet stays open and shows the error.
 */
export function CatalogPickerSheet(props: CatalogPickerSheetProps) {
  const { open, onOpenChange } = props;
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="right"
        className="w-full max-w-none gap-0 p-0 md:max-w-lg"
        data-testid="catalog-picker"
      >
        {open ? <PickerBody {...props} /> : null}
      </SheetContent>
    </Sheet>
  );
}

function PickerBody({
  onOpenChange,
  groups,
  allowNewGroup = true,
  confirmLabel = (n) => (n === 1 ? "Add 1 item" : `Add ${String(n)} items`),
  onConfirm,
  errorMessage = () => DEFAULT_ERROR,
}: CatalogPickerSheetProps) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const searchId = useId();
  const typeId = useId();
  const groupId = useId();
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [costType, setCostType] = useState<CostType | "">("");
  // Insertion order is the order the user chose; the Map holds each item's quantity string.
  const [selected, setSelected] = useState<ReadonlyMap<string, string>>(new Map());
  const showGroups = groups.length > 0 || allowNewGroup;
  const [group, setGroup] = useState<string>(groups[0]?.id ?? (allowNewGroup ? NEW_GROUP : ""));
  const [newName, setNewName] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setTerm(text.trim());
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [text]);

  const query = useInfiniteQuery(
    itemsInfiniteQuery(orgId, { ...EMPTY_FILTERS, q: term, costType }),
  );
  const items = query.data?.pages.flatMap((page) => page.items) ?? [];
  const filtering = term !== "" || costType !== "";

  const count = selected.size;
  const invalid = [...selected.values()].some((q) => quantityInputError(q) !== null);
  const canAdd = count > 0 && count <= MAX_ITEMS && !invalid && !saving;

  function toggle(id: string, on: boolean) {
    setSelected((current) => {
      const next = new Map(current);
      if (on) next.set(id, "1");
      else next.delete(id);
      return next;
    });
  }

  async function confirm() {
    setError(null);
    setSaving(true);
    try {
      const creating = showGroups && group === NEW_GROUP;
      const name = newName.trim();
      await onConfirm({
        groupId: showGroups && !creating && group !== "" ? group : null,
        newGroupName: creating && name !== "" ? name : null,
        items: [...selected].map(([catalogItemId, quantity]) => ({ catalogItemId, quantity })),
      });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  let list;
  if (query.isPending) {
    list = (
      <div role="status" aria-label="Loading items" className="flex flex-col gap-2 p-4">
        <Skeleton className="h-11 w-full" />
        <Skeleton className="h-11 w-full" />
        <Skeleton className="h-11 w-full" />
      </div>
    );
  } else if (query.isError) {
    list = (
      <div className="flex flex-col items-start gap-2 p-4">
        <p role="alert">We couldn&apos;t load the catalog.</p>
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          onClick={() => void query.refetch()}
        >
          Try again
        </Button>
      </div>
    );
  } else if (items.length === 0 && !filtering) {
    list = (
      <div className="flex flex-col items-center gap-3 px-4 py-10 text-center">
        <p className="text-lg font-medium">Your catalog is empty</p>
        <p className="text-sm text-muted-foreground">
          Add items to your catalog first, then pick them here.
        </p>
        <Button asChild className="min-h-11">
          <Link
            to="/catalog/items"
            onClick={() => {
              onOpenChange(false);
            }}
          >
            Go to Items
          </Link>
        </Button>
        <LoadStarterSetSlot context="catalog" />
      </div>
    );
  } else if (items.length === 0) {
    list = <p className="px-4 py-10 text-center text-muted-foreground">No items match</p>;
  } else {
    list = (
      <>
        <ul aria-label="Catalog items" className="flex flex-col divide-y">
          {items.map((item) => {
            const checked = selected.has(item.id);
            const rowId = `${searchId}-${item.id}`;
            return (
              <li key={item.id} className="px-4">
                <div className="flex min-h-11 items-center gap-3 py-1">
                  <Checkbox
                    id={rowId}
                    aria-label={item.name}
                    checked={checked}
                    className="size-5"
                    onCheckedChange={(value) => {
                      toggle(item.id, value === true);
                    }}
                  />
                  <label
                    htmlFor={rowId}
                    className="flex min-h-11 min-w-0 flex-1 cursor-pointer flex-col justify-center"
                  >
                    <span className="truncate font-medium">{item.name}</span>
                    <span className="truncate text-xs text-muted-foreground">
                      {item.cost_code.code} · {COST_TYPE_LABELS[item.cost_type]} · {item.unit} ·{" "}
                      {formatMoney(item.unit_cost)}
                    </span>
                  </label>
                </div>
                {checked ? (
                  <div className="pb-2 pl-8">
                    <QuantityInput
                      id={`${rowId}-quantity`}
                      label={`Quantity for ${item.name}`}
                      value={selected.get(item.id) ?? "1"}
                      onChange={(value) => {
                        setSelected((current) => new Map(current).set(item.id, value));
                      }}
                    />
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
        <div className="p-4">
          <LoadMoreButton
            hasNextPage={query.hasNextPage}
            isFetchingNextPage={query.isFetchingNextPage}
            onLoadMore={() => {
              void query.fetchNextPage();
            }}
          />
        </div>
      </>
    );
  }

  return (
    <>
      <div className="sticky top-0 z-10 flex flex-col gap-2 border-b bg-background p-4 pr-14">
        <SheetHeader>
          <SheetTitle>Add from catalog</SheetTitle>
          <SheetDescription>Search your catalog and pick the items to add.</SheetDescription>
        </SheetHeader>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={searchId}>Search items</Label>
          <Input
            id={searchId}
            type="search"
            className="h-11"
            placeholder="Name or cost code"
            autoComplete="off"
            value={text}
            onChange={(event) => {
              setText(event.target.value);
            }}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={typeId}>Cost type</Label>
          <select
            id={typeId}
            className={selectClass}
            value={costType}
            onChange={(event) => {
              const value = event.target.value;
              setCostType(isCostType(value) ? value : "");
            }}
          >
            <option value="">All cost types</option>
            {COST_TYPES.map((type) => (
              <option key={type} value={type}>
                {COST_TYPE_LABELS[type]}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">{list}</div>
      <div className="sticky bottom-0 flex flex-col gap-3 border-t bg-background p-4">
        {showGroups ? (
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={groupId}>Add to group</Label>
            <select
              id={groupId}
              className={selectClass}
              value={group}
              onChange={(event) => {
                setGroup(event.target.value);
              }}
            >
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
              {allowNewGroup ? <option value={NEW_GROUP}>New group…</option> : null}
            </select>
            {group === NEW_GROUP ? (
              <Input
                aria-label="New group name"
                className="h-11"
                maxLength={120}
                placeholder="Group name (blank for General)"
                value={newName}
                onChange={(event) => {
                  setNewName(event.target.value);
                }}
              />
            ) : null}
          </div>
        ) : null}
        {invalid ? (
          <p role="alert" className="text-sm text-destructive">
            A selected item has an invalid quantity. Fix it in the list (clear the search if it is
            hidden), or clear the selection.
          </p>
        ) : null}
        {count > 0 ? (
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={() => {
              setSelected(new Map());
            }}
          >
            Clear selection
          </Button>
        ) : null}
        {count > MAX_ITEMS ? (
          <p role="alert" className="text-sm text-destructive">
            Add at most {String(MAX_ITEMS)} items at a time.
          </p>
        ) : null}
        {error ? (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}
        <Button
          type="button"
          className="min-h-11 w-full"
          disabled={!canAdd}
          onClick={() => void confirm()}
        >
          {saving ? "Adding…" : confirmLabel(count)}
        </Button>
      </div>
    </>
  );
}
