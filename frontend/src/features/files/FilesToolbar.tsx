import { SearchIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useFilesSearch, useSetFilesSearch } from "./filesSearch";
import { PHOTOS_VIEW_ENABLED } from "./media/PhotosView";
import { KIND_LABELS, type FileKind } from "./types";

const SEARCH_DEBOUNCE_MS = 300;
const KINDS = Object.keys(KIND_LABELS) as FileKind[];

function isKind(value: string): value is FileKind {
  return (KINDS as string[]).includes(value);
}

/** Search by name (debounced), type filter and (with S1-013) the List/Photos toggle (AC4). */
export function FilesToolbar() {
  const search = useFilesSearch();
  const setSearch = useSetFilesSearch();
  const [text, setText] = useState(search.q ?? "");

  // The URL changed elsewhere (Clear search, back button): show it.
  const [lastUrlQ, setLastUrlQ] = useState(search.q);
  if (lastUrlQ !== search.q) {
    setLastUrlQ(search.q);
    setText(search.q ?? "");
  }

  useEffect(() => {
    const q = text.trim() || undefined;
    if (q === search.q) return;
    const timer = setTimeout(() => {
      setSearch({ q });
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [text, search.q, setSearch]);

  return (
    <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:items-end">
      <div className="relative min-w-0 flex-1">
        <Label htmlFor="files-search" className="sr-only">
          Search files
        </Label>
        <SearchIcon
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
        />
        <Input
          id="files-search"
          type="search"
          placeholder="Search by name"
          className="pl-9"
          value={text}
          maxLength={255}
          onChange={(event) => {
            setText(event.target.value);
          }}
        />
      </div>
      <div className="flex min-w-0 items-center gap-2">
        <Label htmlFor="files-kind" className="shrink-0">
          Type
        </Label>
        <select
          id="files-kind"
          className="h-11 min-w-0 flex-1 rounded-md border border-input bg-background px-3 text-base outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 sm:flex-none md:text-sm"
          value={search.kind ?? ""}
          onChange={(event) => {
            const value = event.target.value;
            setSearch({ kind: isKind(value) ? value : undefined });
          }}
        >
          <option value="">All types</option>
          {KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {KIND_LABELS[kind]}
            </option>
          ))}
        </select>
      </div>
      {PHOTOS_VIEW_ENABLED ? <ViewToggle /> : null}
    </div>
  );
}

function ViewToggle() {
  const { view } = useFilesSearch();
  const setSearch = useSetFilesSearch();
  return (
    <div role="group" aria-label="View" className="flex gap-1">
      {(["list", "photos"] as const).map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={(view ?? "list") === option}
          className="h-11 rounded-md border px-3 text-sm aria-pressed:bg-accent"
          onClick={() => {
            setSearch({ view: option === "list" ? undefined : option });
          }}
        >
          {option === "list" ? "List" : "Photos"}
        </button>
      ))}
    </div>
  );
}
