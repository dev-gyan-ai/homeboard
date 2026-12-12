import { useNavigate, useSearch } from "@tanstack/react-router";
import { useCallback } from "react";
import { z } from "zod";

const FILES_ROUTE = "/_builder/projects/$projectId/files";

/**
 * The Files tab's URL search (S1-011). Folder and view live in the URL so S1-012 (folders) and
 * S1-013 (photos view) read them here instead of through props. A bad value is dropped, never
 * an error page.
 */
const fields = {
  folder: z.uuid(),
  view: z.enum(["list", "photos"]),
  q: z.string().trim().min(1).max(255),
  kind: z.enum(["document", "image", "other"]),
};

export type FilesSearch = {
  folder?: string;
  view?: "list" | "photos";
  q?: string;
  kind?: "document" | "image" | "other";
};

function pick<T>(schema: z.ZodType<T>, value: unknown): T | undefined {
  const parsed = schema.safeParse(value);
  return parsed.success ? parsed.data : undefined;
}

export function validateFilesSearch(raw: Record<string, unknown>): FilesSearch {
  const out: FilesSearch = {};
  const folder = pick(fields.folder, raw["folder"]);
  if (folder !== undefined) out.folder = folder;
  const view = pick(fields.view, raw["view"]);
  if (view !== undefined) out.view = view;
  const q = pick(fields.q, raw["q"]);
  if (q !== undefined) out.q = q;
  const kind = pick(fields.kind, raw["kind"]);
  if (kind !== undefined) out.kind = kind;
  return out;
}

export function useFilesSearch(): FilesSearch {
  return useSearch({ from: FILES_ROUTE });
}

/** Merges `patch` into the Files search; `undefined` removes a key. Replaces history. */
export function useSetFilesSearch(): (patch: Partial<FilesSearch>) => void {
  const navigate = useNavigate({ from: "/projects/$projectId/files" });
  return useCallback(
    (patch: Partial<FilesSearch>) => {
      void navigate({
        search: (prev) => {
          const merged: Record<string, unknown> = { ...prev, ...patch };
          return validateFilesSearch(
            Object.fromEntries(Object.entries(merged).filter(([, value]) => value !== undefined)),
          );
        },
        replace: true,
      });
    },
    [navigate],
  );
}
