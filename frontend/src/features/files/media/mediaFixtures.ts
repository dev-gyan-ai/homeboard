import { vi } from "vitest";
import { jsonResponse } from "@/test/render";
import type { FileOut } from "../types";
import { makeFile } from "../folders/testFixtures";
import type { PhotoOut } from "./api";

export { LIST, makeFolder, path, projectId, resetFixtures } from "../folders/testFixtures";

/** A ready image file with a thumbnail link. */
export function makeImage(name: string, overrides: Partial<FileOut> = {}): FileOut {
  const file = makeFile({
    name,
    extension: "jpg",
    kind: "image",
    mime_type: "image/jpeg",
    ...overrides,
  });
  return {
    ...file,
    media: {
      status: "ready",
      thumbnail_url: `http://localhost:9000/thumb/${file.id}.jpg`,
      photo_date: null,
      ...overrides.media,
    },
  };
}

export function makePhoto(file: FileOut, groupDate: string): PhotoOut {
  return { id: file.id, file, group_date: groupDate };
}

/** The `GET /files/{id}/view` answer for `file`. */
export function viewOf(
  file: FileOut,
  extra: { preview_url?: string | null; pdf_url?: string | null } = {},
) {
  return jsonResponse({
    file,
    preview_url: file.kind === "image" ? `http://localhost:9000/preview/${file.id}.jpg` : null,
    pdf_url: null,
    download_url: `http://localhost:9000/download/${file.id}`,
    ...extra,
  });
}

/** Media queries the test wants to match (none: a phone). */
export function stubMedia(...matching: string[]) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: matching.includes(query),
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}
