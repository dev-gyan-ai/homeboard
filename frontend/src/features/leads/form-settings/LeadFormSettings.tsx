import { useId, useRef, useState } from "react";
import { ExternalLinkIcon } from "lucide-react";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { useRotateLeadFormKey, useUpdateLeadForm, type LeadFormSettings } from "./queries";
import { MANUAL_COPY_MESSAGE, useCopy } from "./useCopy";

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError && error.status === 403
    ? "You don't have permission to change the website form."
    : fallback;
}

/** The "Website lead form" settings (S1-007): on/off, hosted link, embed snippet, new link. */
export function LeadFormSettingsView({ form }: { form: LeadFormSettings }) {
  const id = useId();
  const update = useUpdateLeadForm(form.id);
  const rotate = useRotateLeadFormKey(form.id);
  const { copy, manualFor } = useCopy();
  const linkRef = useRef<HTMLInputElement>(null);
  const snippetRef = useRef<HTMLPreElement>(null);
  const [rotateOpen, setRotateOpen] = useState(false);
  const [rotateError, setRotateError] = useState<string | null>(null);

  function toggle(enabled: boolean) {
    update.mutate(enabled, {
      onSuccess: () => {
        toast.success(enabled ? "Website form is on." : "Website form is off.");
      },
      onError: (error) => {
        toast.error(errorText(error, "We couldn't save that change. Please try again."));
      },
    });
  }

  async function confirmRotate() {
    setRotateError(null);
    try {
      await rotate.mutateAsync();
      setRotateOpen(false);
      toast.success("New link created. The old link no longer works.");
    } catch (error) {
      setRotateError(errorText(error, "We couldn't create a new link. Please try again."));
    }
  }

  const statusId = `${id}-status`;
  return (
    <div className="flex max-w-3xl min-w-0 flex-col gap-6">
      <section aria-labelledby={`${id}-intro`} className="flex min-w-0 flex-col gap-2">
        <h2 id={`${id}-intro`} className="text-lg font-semibold">
          Website lead form
        </h2>
        <p className="text-sm text-muted-foreground">
          Visitors fill in this form and their inquiry lands in your leads as New. Share the link or
          paste the snippet into your website.
        </p>
      </section>

      <div className="flex min-h-11 items-center gap-3">
        <Switch
          id={`${id}-enabled`}
          checked={form.enabled}
          disabled={update.isPending}
          aria-describedby={statusId}
          onCheckedChange={toggle}
        />
        <Label htmlFor={`${id}-enabled`} className="min-h-11 flex-1 cursor-pointer items-center">
          Accept website inquiries
        </Label>
      </div>
      <p id={statusId} role="status" className="-mt-4 text-sm text-muted-foreground">
        {form.enabled
          ? "The form is on. Visitors can send you inquiries."
          : "The form is off. Anyone opening the link sees that it isn't available."}
      </p>

      <section className="flex min-w-0 flex-col gap-2">
        <Label htmlFor={`${id}-link`}>Form link</Label>
        <div className="flex min-w-0 flex-col gap-2 sm:flex-row">
          <Input
            id={`${id}-link`}
            ref={linkRef}
            readOnly
            value={form.public_url}
            className="min-w-0 flex-1"
            onFocus={(event) => {
              event.currentTarget.select();
            }}
          />
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              className="h-11"
              onClick={() => void copy("link", form.public_url, linkRef.current)}
            >
              Copy link
            </Button>
            {form.enabled ? (
              <Button asChild variant="outline" className="h-11">
                <a href={form.public_url} target="_blank" rel="noopener noreferrer">
                  Preview
                  <ExternalLinkIcon aria-hidden="true" />
                  <span className="sr-only"> (opens in a new tab)</span>
                </a>
              </Button>
            ) : null}
          </div>
        </div>
        {!form.enabled ? (
          <p className="text-sm text-muted-foreground">
            Preview unavailable while the form is off.
          </p>
        ) : null}
        {manualFor === "link" ? (
          <p role="status" className="text-sm text-destructive">
            {MANUAL_COPY_MESSAGE}
          </p>
        ) : null}
      </section>

      <section className="flex min-w-0 flex-col gap-2">
        <Label id={`${id}-snippet-label`}>Embed snippet</Label>
        <p className="text-sm text-muted-foreground">
          Paste this into your website where the form should appear. It needs no script.
        </p>
        <div className="max-w-full min-w-0 overflow-x-auto rounded-md border bg-muted/40">
          <pre
            id={`${id}-snippet`}
            ref={snippetRef}
            tabIndex={0}
            aria-labelledby={`${id}-snippet-label`}
            className={cn("w-max min-w-full p-3 font-mono text-xs whitespace-pre")}
          >
            {form.embed_snippet}
          </pre>
        </div>
        <div>
          <Button
            type="button"
            variant="outline"
            className="h-11"
            onClick={() => void copy("snippet", form.embed_snippet, snippetRef.current)}
          >
            Copy snippet
          </Button>
        </div>
        {manualFor === "snippet" ? (
          <p role="status" className="text-sm text-destructive">
            {MANUAL_COPY_MESSAGE}
          </p>
        ) : null}
      </section>

      <section className="flex min-w-0 flex-col gap-2 border-t pt-4">
        <h3 className="text-base font-semibold">Create a new link</h3>
        <p className="text-sm text-muted-foreground">
          Use this if the link was shared somewhere you no longer want it. The old link and any
          snippet already pasted will stop working.
        </p>
        <div>
          <AlertDialog
            open={rotateOpen}
            onOpenChange={(next) => {
              setRotateOpen(next);
              if (!next) setRotateError(null);
            }}
          >
            <AlertDialogTrigger asChild>
              <Button type="button" variant="outline" className="h-11">
                Create a new link
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Create a new link?</AlertDialogTitle>
                <AlertDialogDescription>
                  Your current link and any snippet you&apos;ve pasted will stop working. You will
                  need to paste the new snippet into your website.
                </AlertDialogDescription>
              </AlertDialogHeader>
              {rotateError ? (
                <p role="alert" className="text-sm text-destructive">
                  {rotateError}
                </p>
              ) : null}
              <AlertDialogFooter>
                <AlertDialogCancel disabled={rotate.isPending}>Cancel</AlertDialogCancel>
                <Button
                  type="button"
                  variant="destructive"
                  disabled={rotate.isPending}
                  onClick={() => void confirmRotate()}
                >
                  {rotate.isPending ? "Creating…" : "Create new link"}
                </Button>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>
      </section>
    </div>
  );
}
