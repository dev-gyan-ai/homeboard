import { MailIcon, PhoneIcon, StickyNoteIcon, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { KIND_LABELS } from "./activityText";
import type { ActivityKind } from "./queries";

const KINDS: { value: ActivityKind; icon: LucideIcon }[] = [
  { value: "note", icon: StickyNoteIcon },
  { value: "call", icon: PhoneIcon },
  { value: "email", icon: MailIcon },
];

/** Note / Call / Email quick-pick buttons (44 px targets, `aria-pressed`). */
export function KindPicker({
  value,
  onChange,
  disabled = false,
}: {
  value: ActivityKind;
  onChange: (kind: ActivityKind) => void;
  disabled?: boolean;
}) {
  return (
    <div role="group" aria-label="Type" className="flex gap-2">
      {KINDS.map(({ value: kind, icon: Icon }) => (
        <Button
          key={kind}
          type="button"
          variant={value === kind ? "default" : "outline"}
          aria-pressed={value === kind}
          disabled={disabled}
          className="min-h-11 flex-1 sm:flex-none"
          onClick={() => {
            onChange(kind);
          }}
        >
          <Icon aria-hidden="true" />
          {KIND_LABELS[kind]}
        </Button>
      ))}
    </div>
  );
}
