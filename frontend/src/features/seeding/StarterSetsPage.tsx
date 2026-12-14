import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/EmptyState";
import { CatalogSubNav } from "@/features/catalog/CatalogSubNav";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { ApplyPackSheet } from "./ApplyPackSheet";
import { ASK_OWNER_MESSAGE } from "./messages";
import { useAppliedPacks, useStarterPacks, type AppliedPack, type StarterPack } from "./queries";

const WHEN = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short" });

function formatWhen(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : WHEN.format(date);
}

/** Starter sets: choose a business type and load its cost codes, items and templates (S2-012). */
export function StarterSetsPage() {
  const canLoad = usePermission(PERM.ORG_MANAGE);
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <CatalogSubNav />
      <h1 className="text-2xl font-semibold">Starter sets</h1>
      {canLoad ? (
        <OwnerView />
      ) : (
        <p className="text-sm text-muted-foreground">{ASK_OWNER_MESSAGE}</p>
      )}
    </div>
  );
}

function OwnerView() {
  const packs = useStarterPacks(true);
  const applied = useAppliedPacks(true);
  const [choice, setChoice] = useState<StarterPack | null>(null);

  if (packs.isPending) {
    return (
      <p role="status" className="text-sm text-muted-foreground">
        Loading starter sets...
      </p>
    );
  }
  if (packs.isError) {
    return (
      <div role="alert" className="flex flex-col items-start gap-2 text-sm">
        <p>We couldn't load the starter sets.</p>
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          onClick={() => void packs.refetch()}
        >
          Try again
        </Button>
      </div>
    );
  }
  if (packs.data.length === 0) {
    return <EmptyState title="No starter sets available">Check back later.</EmptyState>;
  }
  const history = applied.data ?? [];
  const nameOf = (id: string) => packs.data.find((p) => p.id === id)?.name ?? id;

  return (
    <>
      <p className="text-sm text-muted-foreground">
        Pick the set that fits your business. It adds cost codes, items and an estimate template.
        Anything you already have is left exactly as it is.
      </p>
      <ul className="flex flex-col gap-3 md:grid md:grid-cols-3" aria-label="Starter sets">
        {packs.data.map((pack) => {
          const loaded = history.find((h) => h.pack_id === pack.id);
          return (
            <li key={pack.id} className="flex min-w-0 flex-col gap-3 rounded-xl border p-4">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-semibold">{pack.name}</h2>
                {loaded ? (
                  <Badge variant="secondary">
                    Loaded: {pack.name}, version {loaded.pack_version}
                  </Badge>
                ) : null}
              </div>
              <p className="text-sm text-muted-foreground">{pack.description}</p>
              <p className="text-sm">
                {pack.counts.cost_codes} cost codes, {pack.counts.items} items,{" "}
                {pack.counts.templates} templates
              </p>
              <Button
                type="button"
                className="mt-auto min-h-11"
                aria-label={`Load ${pack.name}`}
                onClick={() => {
                  setChoice(pack);
                }}
              >
                Load
              </Button>
            </li>
          );
        })}
      </ul>
      <section aria-labelledby="history-heading" className="flex flex-col gap-2">
        <h2 id="history-heading" className="text-lg font-semibold">
          Loaded so far
        </h2>
        {applied.isPending ? (
          <p role="status" className="text-sm text-muted-foreground">
            Loading history...
          </p>
        ) : applied.isError ? (
          <p role="alert" className="text-sm">
            We couldn't load the history.{" "}
            <button
              type="button"
              className="min-h-11 underline"
              onClick={() => void applied.refetch()}
            >
              Try again
            </button>
          </p>
        ) : history.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing has been loaded yet.</p>
        ) : (
          <ul className="flex flex-col divide-y rounded-lg border text-sm">
            {history.map((entry) => (
              <HistoryRow key={entry.id} entry={entry} name={nameOf(entry.pack_id)} />
            ))}
          </ul>
        )}
      </section>
      <ApplyPackSheet
        pack={choice}
        onClose={() => {
          setChoice(null);
        }}
      />
    </>
  );
}

function HistoryRow({ entry, name }: { entry: AppliedPack; name: string }) {
  const added =
    entry.counts.cost_codes.added + entry.counts.items.added + entry.counts.templates.added;
  return (
    <li className="flex flex-col gap-0.5 p-3">
      <span className="font-medium">
        {name}, version {entry.pack_version}
      </span>
      <span className="text-muted-foreground">
        {formatWhen(entry.applied_at)}
        {entry.applied_by ? ` by ${entry.applied_by.display_name}` : ""} · {added} added
      </span>
    </li>
  );
}
