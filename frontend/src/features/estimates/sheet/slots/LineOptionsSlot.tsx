import { useState, type ReactNode } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { LINE_TYPES, LINE_TYPE_LABELS, type LineType } from "../lineTypes";
import type { LinePatch, SheetLine } from "../types";

const ALTERNATE_TO_MAX = 200;

type Props = {
  line: SheetLine;
  editable: boolean;
  onChange: (patch: LinePatch) => void;
};

function SwitchRow({
  id,
  label,
  checked,
  onCheckedChange,
}: {
  id: string;
  label: string;
  checked: boolean;
  onCheckedChange: (value: boolean) => void;
}) {
  return (
    <label
      htmlFor={id}
      className="flex min-h-11 min-w-11 cursor-pointer items-center justify-between gap-3 text-sm"
    >
      <span>{label}</span>
      <Switch id={id} checked={checked} onCheckedChange={onCheckedChange} />
    </label>
  );
}

function AlternateTo({ line, onChange }: { line: SheetLine; onChange: Props["onChange"] }) {
  const [draft, setDraft] = useState<string | undefined>(undefined);
  const saved = line.alternate_to ?? "";
  const commit = () => {
    if (draft === undefined) return;
    const text = draft.trim();
    setDraft(undefined);
    if (text !== saved) onChange({ alternate_to: text === "" ? null : text });
  };
  const id = `line-${line.id}-alternate-to`;
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={id}>Alternate to</Label>
      <Input
        id={id}
        value={draft ?? saved}
        maxLength={ALTERNATE_TO_MAX}
        autoComplete="off"
        className="min-h-11"
        placeholder="Line or group this replaces"
        onChange={(event) => {
          setDraft(event.target.value);
        }}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            event.preventDefault();
            commit();
          }
        }}
      />
    </div>
  );
}

/**
 * Line type, taxable, optional "Include in total" and "Alternate to" controls (S2-008). The
 * server normalises the flags, so a type change just sends the new type. Read-only text when
 * the estimate is not editable.
 */
export function LineOptionsSlot({ line, editable, onChange }: Props): ReactNode {
  const typeId = `line-${line.id}-type`;
  if (!editable) {
    return (
      <div className="flex flex-col gap-1 text-sm text-muted-foreground">
        <p>{`Type: ${LINE_TYPE_LABELS[line.line_type]}`}</p>
        <p>{line.is_taxable ? "Taxable" : "Not taxable"}</p>
        {line.line_type === "optional" ? (
          <p>{line.is_included ? "Included in total" : "Not included in total"}</p>
        ) : null}
        {line.line_type === "alternate" && line.alternate_to ? (
          <p className="[overflow-wrap:anywhere]">{`Alternate to: ${line.alternate_to}`}</p>
        ) : null}
      </div>
    );
  }
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex min-w-0 flex-col gap-1.5">
        <Label htmlFor={typeId}>Line type</Label>
        <select
          id={typeId}
          value={line.line_type}
          className="min-h-11 w-full rounded-md border border-input bg-background px-3 text-sm"
          onChange={(event) => {
            onChange({ line_type: event.target.value as LineType });
          }}
        >
          {LINE_TYPES.map((type) => (
            <option key={type} value={type}>
              {LINE_TYPE_LABELS[type]}
            </option>
          ))}
        </select>
      </div>
      <SwitchRow
        id={`line-${line.id}-taxable`}
        label="Taxable"
        checked={line.is_taxable}
        onCheckedChange={(value) => {
          onChange({ is_taxable: value });
        }}
      />
      {line.line_type === "optional" ? (
        <SwitchRow
          id={`line-${line.id}-included`}
          label="Include in total"
          checked={line.is_included}
          onCheckedChange={(value) => {
            onChange({ is_included: value });
          }}
        />
      ) : null}
      {line.line_type === "alternate" ? <AlternateTo line={line} onChange={onChange} /> : null}
    </div>
  );
}
