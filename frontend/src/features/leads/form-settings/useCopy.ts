import { useCallback, useState } from "react";
import { toast } from "sonner";

export const MANUAL_COPY_MESSAGE =
  "Copy blocked by your browser. The text is selected: press Ctrl+C (or long-press and Copy).";

/** Selects all the text of an input, textarea or any element, so the user can copy by hand. */
export function selectText(element: HTMLElement | null) {
  if (!element) return;
  if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) {
    element.focus();
    element.select();
    return;
  }
  const selection = window.getSelection();
  if (!selection) return;
  const range = document.createRange();
  range.selectNodeContents(element);
  selection.removeAllRanges();
  selection.addRange(range);
}

/**
 * Copy text to the clipboard (S1-007 AC2). Success: a "Copied" toast. Blocked or unavailable:
 * the text is selected in `element` and `manualFor` names the field that needs a manual copy.
 */
export function useCopy() {
  const [manualFor, setManualFor] = useState<string | null>(null);

  const copy = useCallback(async (id: string, text: string, element: HTMLElement | null) => {
    try {
      // `navigator.clipboard` is missing on insecure pages; the TypeError lands in the catch.
      await navigator.clipboard.writeText(text);
      setManualFor(null);
      toast.success("Copied");
    } catch {
      selectText(element);
      setManualFor(id);
    }
  }, []);

  return { copy, manualFor };
}
