import { useId, useMemo, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { ApiError, errorDetails } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formErrorMessage } from "@/features/auth/serverErrors";
import { useUpdateTimezone } from "./hooks";
import { orgKeys } from "./queries";
import {
  filterTimeZones,
  supportedTimeZones,
  TIMEZONE_INVALID_MESSAGE,
  timeZoneLabel,
  timeZoneOffset,
} from "./timezones";

const timeZoneSchema = z.object({ timezone: z.string().min(1, TIMEZONE_INVALID_MESSAGE) });
type TimeZoneValues = z.infer<typeof timeZoneSchema>;

const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm";

/**
 * Owner-only time zone picker (S1-001 AC11): a search box narrows a native `<select>` of IANA
 * zones (the S1 picker pattern; the phone's own picker opens on tap). The current choice always
 * stays in the list, so filtering never changes the value.
 */
export function TimeZoneForm({ orgId, current }: { orgId: string; current: string }) {
  const update = useUpdateTimezone();
  const queryClient = useQueryClient();
  const id = useId();
  const searchId = `${id}-search`;
  const selectId = `${id}-zone`;
  const errorId = `${id}-error`;
  const [query, setQuery] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const zones = useMemo(() => {
    const known = supportedTimeZones();
    // A zone the server stored but this browser doesn't list (an alias) still shows as chosen.
    return known.includes(current) ? known : [current, ...known];
  }, [current]);

  const form = useForm<TimeZoneValues>({
    resolver: zodResolver(timeZoneSchema),
    values: { timezone: current },
  });
  const selected = useWatch({ control: form.control, name: "timezone" });
  const fieldError = form.formState.errors.timezone?.message;

  const matches = useMemo(() => filterTimeZones(zones, query), [zones, query]);
  const options = useMemo(
    () => (matches.includes(selected) ? matches : [selected, ...matches]),
    [matches, selected],
  );
  const offsets = useMemo(() => {
    const now = new Date();
    return new Map(options.map((zone) => [zone, timeZoneOffset(zone, now)]));
  }, [options]);

  const submit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await update.mutateAsync(values.timezone);
      toast.success("Time zone saved.");
    } catch (err) {
      const zoneError =
        err instanceof ApiError && err.status === 422
          ? errorDetails(err).find((d) => d.field === "body.timezone")
          : undefined;
      if (zoneError) {
        // Plain wording by code, never the raw validator text.
        form.setError("timezone", { type: "server", message: TIMEZONE_INVALID_MESSAGE });
        form.setFocus("timezone");
      } else if (err instanceof ApiError && err.status === 403) {
        setFormError("Only the company owner can change the time zone.");
        // The role may have changed: refresh it so the screen turns read-only.
        void queryClient.invalidateQueries({ queryKey: orgKeys.current(orgId) });
      } else if (err instanceof ApiError && err.status === 429) {
        setFormError(formErrorMessage(err));
      } else {
        setFormError("We couldn't save the time zone. Please try again.");
      }
    }
  });

  const unchanged = selected === current;

  return (
    <form
      onSubmit={(e) => void submit(e)}
      noValidate
      className="flex flex-col gap-4"
      aria-busy={update.isPending}
    >
      {formError ? (
        <Alert variant="destructive">
          <AlertDescription>{formError}</AlertDescription>
        </Alert>
      ) : null}
      <div className="flex flex-col gap-2">
        <Label htmlFor={searchId}>Search time zones</Label>
        <Input
          id={searchId}
          type="search"
          inputMode="search"
          autoComplete="off"
          placeholder="City or region, for example Chicago"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
          }}
        />
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {matches.length === 0
            ? "No time zones match your search."
            : `${String(matches.length)} ${matches.length === 1 ? "time zone matches" : "time zones match"}.`}
        </p>
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor={selectId}>Time zone</Label>
        <select
          id={selectId}
          className={selectClass}
          aria-invalid={fieldError ? true : undefined}
          aria-describedby={fieldError ? errorId : undefined}
          {...form.register("timezone", {
            onChange: () => {
              form.clearErrors("timezone");
            },
          })}
        >
          {options.map((zone) => {
            const offset = offsets.get(zone);
            return (
              <option key={zone} value={zone}>
                {offset ? `${timeZoneLabel(zone)} (${offset})` : timeZoneLabel(zone)}
              </option>
            );
          })}
        </select>
        {fieldError ? (
          <p id={errorId} className="text-sm text-destructive">
            {fieldError}
          </p>
        ) : null}
      </div>
      <Button
        type="submit"
        className="w-full sm:w-auto sm:self-start"
        disabled={update.isPending || unchanged}
      >
        {update.isPending ? "Saving…" : "Save time zone"}
      </Button>
    </form>
  );
}
