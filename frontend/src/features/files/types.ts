import type { components } from "@/api/schema";

export type FileOut = components["schemas"]["FileOut"];
export type FileKind = components["schemas"]["FileKind"];

/**
 * Upload limits and the allowlist, mirroring `backend/app/modules/files/types.py` (S1-011 AC3).
 * The screen checks first so a bad file is refused before any upload starts; the server checks
 * again and is the authority.
 */
export const MAX_FILE_BYTES = 100 * 1024 * 1024;
export const MAX_FILE_MB = 100;
export const MAX_BATCH_FILES = 20;
export const MAX_NAME_LENGTH = 255;

const OFFICE = [
  "application/msword",
  "application/vnd.ms-*",
  "application/vnd.openxmlformats-officedocument.*",
] as const;
const IMAGE = ["image/*"] as const;

type AllowedType = { kind: FileKind; declared: readonly string[] };

function doc(mime: string, ...extra: readonly string[]): AllowedType {
  return { kind: "document", declared: [mime, ...extra] };
}

const image: AllowedType = { kind: "image", declared: IMAGE };

export const ALLOWED_TYPES: Readonly<Record<string, AllowedType>> = {
  pdf: doc("application/pdf", "application/x-pdf"),
  doc: doc("application/msword", ...OFFICE),
  docx: doc("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ...OFFICE),
  xls: doc("application/vnd.ms-excel", ...OFFICE),
  xlsx: doc("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ...OFFICE),
  ppt: doc("application/vnd.ms-powerpoint", ...OFFICE),
  pptx: doc("application/vnd.openxmlformats-officedocument.presentationml.presentation", ...OFFICE),
  csv: doc("text/csv", "text/plain", "application/csv", "application/vnd.ms-excel"),
  txt: doc("text/plain"),
  jpg: image,
  jpeg: image,
  png: image,
  gif: image,
  webp: image,
  heic: image,
  heif: image,
  tif: image,
  tiff: image,
  dwg: {
    kind: "other",
    declared: [
      "image/vnd.dwg",
      "image/x-dwg",
      "application/acad",
      "application/x-acad",
      "application/autocad_dwg",
      "application/dwg",
      "application/x-dwg",
      "application/x-autocad",
      "drawing/dwg",
    ],
  },
  zip: {
    kind: "other",
    declared: [
      "application/zip",
      "application/x-zip-compressed",
      "application/x-zip",
      "multipart/x-zip",
    ],
  },
};

/** The file picker's `accept` list: every allowed extension. */
export const ACCEPT_ATTRIBUTE = Object.keys(ALLOWED_TYPES)
  .map((ext) => `.${ext}`)
  .join(",");

const NEVER_DECLARED = new Set(["image/svg+xml", "text/html", "application/xhtml+xml"]);

/** The lower-case text after the last dot, or undefined if there is none (as the server does). */
export function extensionOf(name: string): string | undefined {
  const dot = name.lastIndexOf(".");
  if (dot < 0) return undefined;
  const stem = name.slice(0, dot);
  const ext = name.slice(dot + 1);
  if (!ext || !stem.trim()) return undefined;
  return ext.toLowerCase();
}

function declaredTypeOk(allowed: AllowedType, declared: string): boolean {
  const value = (declared.split(";", 1)[0] ?? "").trim().toLowerCase();
  if (value === "" || value === "application/octet-stream") return true;
  if (NEVER_DECLARED.has(value)) return false;
  return allowed.declared.some((accepted) =>
    accepted.endsWith("*")
      ? value.startsWith(accepted.slice(0, -1)) && value.length > accepted.length - 1
      : value === accepted,
  );
}

/** A file name as quoted in a message (long names shortened, as the server does). */
export function shownName(name: string): string {
  return name.length <= 80 ? name : `${name.slice(0, 77)}...`;
}

/** Plain wording for each upload problem; also used for the server's codes (AC3). */
export const uploadProblem = {
  nameMissing: () => "A file needs a name.",
  nameTooLong: (name: string) =>
    `${shownName(name)}: the name is longer than ${String(MAX_NAME_LENGTH)} characters.`,
  noType: (name: string) => `${shownName(name)} has no file type (like .pdf or .jpg).`,
  typeNotAllowed: (name: string) => `${shownName(name)}: this type of file can't be uploaded.`,
  typeMismatch: (name: string) => {
    const ext = extensionOf(name);
    return ext
      ? `${shownName(name)} doesn't look like a .${ext} file.`
      : `${shownName(name)}: this type of file can't be uploaded.`;
  },
  tooLarge: (name: string) => `${shownName(name)} is larger than ${String(MAX_FILE_MB)} MB.`,
  tooMany: (count: number) =>
    `You can upload up to ${String(MAX_BATCH_FILES)} files at a time. You chose ${String(count)}.`,
} as const;

/**
 * Why `file` can't be uploaded, naming the file and the limit, or null if it passes the same
 * checks the server makes (AC3).
 */
export function checkFile(file: { name: string; size: number; type: string }): string | null {
  const name = file.name.trim();
  if (!name) return uploadProblem.nameMissing();
  if (name.length > MAX_NAME_LENGTH) return uploadProblem.nameTooLong(name);
  const ext = extensionOf(name);
  if (ext === undefined) return uploadProblem.noType(name);
  const allowed = ALLOWED_TYPES[ext];
  if (!allowed) return uploadProblem.typeNotAllowed(name);
  if (!declaredTypeOk(allowed, file.type)) return uploadProblem.typeMismatch(name);
  if (file.size > MAX_FILE_BYTES) return uploadProblem.tooLarge(name);
  if (file.size <= 0) return `${shownName(name)} is empty.`;
  return null;
}

export const KIND_LABELS: Record<FileKind, string> = {
  document: "Documents",
  image: "Images",
  other: "Other",
};
