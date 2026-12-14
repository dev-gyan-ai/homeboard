import { CheckCircle2Icon, Loader2Icon } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { applyErrorMessage, KIND_LABEL, skipReasonText, skipRowLabel } from "./messages";
import { useApplyPack, type PackApplyResult, type StarterPack } from "./queries";

/**
 * Confirm and run a starter set (S2-012 AC1, AC8, AC11): a full-screen sheet below `md`.
 * The button is disabled with a spinner while the request runs, so a double click cannot apply
 * twice; the sheet then shows what was added and what was left alone.
 */
export function ApplyPackSheet({
  pack,
  onClose,
}: {
  pack: StarterPack | null;
  onClose: () => void;
}) {
  const apply = useApplyPack();
  const close = () => {
    if (apply.isPending) return;
    apply.reset();
    onClose();
  };
  return (
    <Sheet
      open={pack !== null}
      onOpenChange={(next) => {
        if (!next) close();
      }}
    >
      <SheetContent
        side="right"
        className="w-full max-w-none overflow-y-auto md:max-w-lg"
        aria-describedby={undefined}
      >
        {pack ? <ApplyPackBody key={pack.id} pack={pack} apply={apply} onClose={close} /> : null}
      </SheetContent>
    </Sheet>
  );
}

function ApplyPackBody({
  pack,
  apply,
  onClose,
}: {
  pack: StarterPack;
  apply: ReturnType<typeof useApplyPack>;
  onClose: () => void;
}) {
  if (apply.data) return <ResultView result={apply.data} pack={pack} onClose={onClose} />;
  const pending = apply.isPending;
  return (
    <>
      <SheetHeader className="pr-12">
        <SheetTitle className="text-lg">Load {pack.name}?</SheetTitle>
        <SheetDescription>{pack.description}</SheetDescription>
      </SheetHeader>
      <div className="flex flex-col gap-3 text-sm">
        <p>This will add what is missing from your organization:</p>
        <ul className="list-disc pl-5">
          <li>{pack.counts.cost_codes} cost codes</li>
          <li>{pack.counts.items} catalog items</li>
          <li>{pack.counts.templates} estimate templates</li>
        </ul>
        <p className="font-medium">Existing items are never changed.</p>
        {apply.isError ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{applyErrorMessage(apply.error)}</AlertDescription>
          </Alert>
        ) : null}
      </div>
      <div className="mt-auto flex flex-col gap-2 sm:flex-row-reverse">
        <Button
          type="button"
          className="min-h-11"
          disabled={pending}
          onClick={() => {
            if (!pending) apply.mutate(pack.id);
          }}
        >
          {pending ? <Loader2Icon aria-hidden="true" className="animate-spin" /> : null}
          {pending ? "Loading starter set..." : "Load starter set"}
        </Button>
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          disabled={pending}
          onClick={onClose}
        >
          Cancel
        </Button>
      </div>
    </>
  );
}

function ResultView({
  result,
  pack,
  onClose,
}: {
  result: PackApplyResult;
  pack: StarterPack;
  onClose: () => void;
}) {
  const rows: [string, PackApplyResult["cost_codes"]][] = [
    ["Cost codes", result.cost_codes],
    ["Items", result.items],
    ["Templates", result.templates],
  ];
  return (
    <>
      <SheetHeader className="pr-12">
        <SheetTitle className="flex items-center gap-2 text-lg">
          <CheckCircle2Icon aria-hidden="true" className="size-5 text-green-700" />
          {pack.name} loaded
        </SheetTitle>
        <SheetDescription>Version {result.pack_version}</SheetDescription>
      </SheetHeader>
      <dl className="flex flex-col divide-y rounded-lg border text-sm" aria-label="Result">
        {rows.map(([label, kind]) => (
          <div key={label} className="flex flex-wrap items-baseline justify-between gap-2 p-3">
            <dt className="font-medium">{label}</dt>
            <dd>
              {kind.added} added, {kind.skipped} skipped
            </dd>
          </div>
        ))}
      </dl>
      {result.skipped.length > 0 ? (
        <section aria-labelledby="skipped-heading" className="flex min-w-0 flex-col gap-2">
          <h3 id="skipped-heading" className="text-sm font-semibold">
            Left as it was ({result.skipped.length})
          </h3>
          <ul className="flex max-h-72 flex-col divide-y overflow-y-auto rounded-lg border text-sm">
            {result.skipped.map((row) => (
              <li
                key={`${row.kind}:${row.key}:${row.reason}`}
                className="flex flex-col gap-0.5 p-3"
              >
                <span className="font-medium break-words">
                  {KIND_LABEL[row.kind]}: {skipRowLabel(row)}
                </span>
                <span className="text-muted-foreground">{skipReasonText(row)}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <Button type="button" className="mt-auto min-h-11" onClick={onClose}>
        Done
      </Button>
    </>
  );
}
