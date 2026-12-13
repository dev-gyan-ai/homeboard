import { vi } from "vitest";
import { jsonResponse } from "@/test/render";
import type { FileOut } from "../types";
import type { FolderOut } from "./api";

export const projectId = "0198f0a0-0000-7000-8000-00000000f001";
export const FOLDERS = `GET /api/v1/projects/${projectId}/folders`;
export const LIST = `GET /api/v1/projects/${projectId}/files`;
export const path = `/projects/${projectId}/files`;

let seq = 0;
export function resetFixtures() {
  seq = 0;
}

export function makeFolder(overrides: Partial<FolderOut> = {}): FolderOut {
  seq += 1;
  return {
    id: `0198f0a0-0000-7000-8000-f${String(seq).padStart(11, "0")}`,
    parent_id: null,
    name: `Folder ${String(seq)}`,
    depth: 1,
    is_default: false,
    visible_to_client: false,
    visible_to_subs: false,
    file_count: 0,
    child_count: 0,
    ...overrides,
  };
}

export function makeFile(overrides: Partial<FileOut> = {}): FileOut {
  seq += 1;
  return {
    id: `0198f0a0-0000-7000-8000-a${String(seq).padStart(11, "0")}`,
    project_id: projectId,
    folder_id: null,
    name: `file-${String(seq)}.pdf`,
    extension: "pdf",
    kind: "document",
    mime_type: "application/pdf",
    size_bytes: 2048,
    uploaded_by: { id: "0198f0a0-0000-7000-8000-000000000001", name: "Ada Builder" },
    uploaded_at: "2026-12-12T15:04:00Z",
    visible_to_client: false,
    visible_to_subs: false,
    media: { status: "none", thumbnail_url: null, photo_date: null },
    ...overrides,
  };
}

export const foldersResponse = (folders: FolderOut[]) => () => jsonResponse(folders);
export const filesPage = (items: FileOut[]) => () => jsonResponse({ items, next_cursor: null });

/** Media queries the test wants to match (none: a phone). */
export function stubMedia(...matching: string[]) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: matching.includes(query),
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

/** Plans (with Structural inside, which holds Rev A) and Permits: a 3-level tree. */
export function sampleTree() {
  const plans = makeFolder({ name: "Plans", is_default: true, child_count: 1, file_count: 2 });
  const structural = makeFolder({
    name: "Structural",
    parent_id: plans.id,
    depth: 2,
    child_count: 1,
  });
  const revA = makeFolder({ name: "Rev A", parent_id: structural.id, depth: 3 });
  const permits = makeFolder({ name: "Permits", is_default: true });
  return { plans, structural, revA, permits, all: [permits, plans, structural, revA] };
}
