# 0004: Libraries for HEIC thumbnails, in-app PDF viewing and time-zone data

| Field | Value |
|---|---|
| Status | accepted |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S1-001 (organization local date), S1-013 (thumbnails, previews, PDF viewer); also used by S1-005, S1-010, S1-014 |

## Context
Sprint 1 needs three things that `tech-stack.md` doesn't cover:

1. **HEIC photos.** iPhones save photos as HEIC by default, and S1-013 AC1 requires thumbnails for HEIC. The tech stack names **Pillow** for images, but Pillow can't decode HEIC by itself. Most browsers (everything except Safari) can't show HEIC either, so without a server-side conversion an iPhone photo has no preview on Android or desktop.
2. **PDF viewing with paging and zoom on phones** (S1-013 AC3). Android Chrome has no built-in PDF viewer (it downloads the file), and iOS Safari shows only a static first page inside an `<iframe>`. Our S0-011 Content-Security-Policy also blocks framing storage URLs (`default-src 'self'`, no `frame-src`). So "open in the browser's viewer" doesn't meet the AC on the main field device.
3. **Time-zone data.** Several S1 tickets compare dates on the organization's local day (S1-005, S1-010, S1-013, S1-014). Python's `zoneinfo` reads the operating system's time-zone database. Slim container images and serverless runtimes don't reliably ship it (newer Debian slim bases have dropped it from the default install, and we don't control the Vercel image), so `ZoneInfo("America/New_York")` can fail at run time.

## Options considered
**HEIC**
1. **`pillow-heif`** (BSD-3, binary wheels bundling libheif; registers a Pillow plugin with one call). Pros: works through our existing Pillow code; manylinux wheels, so no system libraries on Vercel. Cons: adds about 10 MB to the function bundle; a native component to keep patched.
2. **No HEIC previews** (icon + Download only). Pros: no dependency. Cons: iPhone photos, the most common field upload, get no thumbnail on most devices; fails S1-013 AC1 as written.
3. **Convert in the browser** (e.g. `heic2any`). Cons: slow on phones, large WASM bundle, and only helps the uploader's own device.

**PDF**
1. **`pdfjs-dist`** (Mozilla PDF.js, Apache-2.0), lazy-loaded only when a PDF is opened; its worker is bundled as a same-origin asset, so the current CSP (`script-src 'self'`) works, and PDFs are fetched from R2 through the existing `connect-src`. Pros: the same viewer on every device, paging and zoom under our control. Cons: about 1 MB extra in a lazily loaded chunk; a PDF parser running in the browser (well maintained, widely used).
2. **Browser viewer in a new tab** (signed inline link). Pros: no dependency. Cons: downloads instead of viewing on Android; fails AC3 on phones.
3. **`react-pdf`** (a wrapper around PDF.js). Cons: an extra layer over option 1 with no real benefit for one viewer.

**Time zones**
1. **`tzdata`** (the PyPI package maintained by the CPython core team, recommended by PEP 615 as `zoneinfo`'s fallback). Pros: pure data, no code, about 500 KB; same behavior in Docker, CI and Vercel. Cons: one more dependency to keep current (tz rules change a few times a year).
2. **Install the OS `tzdata` package in the Dockerfile.** Cons: doesn't help on Vercel, where we don't control the image.

## Decision
Add three dependencies, each used in one place:
- **Backend runtime:** `pillow-heif` (registered once in `files/media_processing.py`, used only by the S1-013 thumbnail job) and `tzdata` (read only through `zoneinfo`). Pillow itself, already in the tech stack, moves into the runtime dependencies with S1-013.
- **Frontend runtime:** `pdfjs-dist`, imported only through a dynamic `import()` in the S1-013 PDF viewer.

**If rejected:** S1-013 ships HEIC as "No preview" (icon + Download), and PDFs open in a new tab with the browser's viewer. The product manager would then need to relax S1-013 AC1 (HEIC) and AC3 (PDF paging/zoom on phones). Without `tzdata`, S1-001 would install the OS package in the Dockerfile and we'd need to verify zone data exists on Vercel.

## Consequences
- The Vercel function bundle grows by about 11 MB (pillow-heif + tzdata), on top of boto3 and Pillow. S0-011's bundle-size check must be re-run after S1-011 and S1-013.
- `npm audit`/`pip-audit` (when enabled) cover the new packages; libheif and PDF.js both have occasional security releases, so Dependabot must include them.
- `tech-stack.md` changes, applied only after acceptance:
  - §3 Images row: "**Pillow** (+ `pillow-heif` for HEIC) | Thumbnails, previews, EXIF handling for job photos".
  - §3 add a row: "Time zones | stdlib `zoneinfo` + `tzdata` package | Organization-local dates".
  - §2 add a row: "PDF viewing | **PDF.js** (`pdfjs-dist`), lazy-loaded | In-app plan and document viewer".

## Human decision (2026-12-12)
Accepted by the human: `pillow-heif`, `pdfjs-dist` and `tzdata` are added. Related security call: `'wasm-unsafe-eval'` is **not** added to the app CSP for now (some scanned PDFs may render images blank; Download still works). Revisit if builders report it.
