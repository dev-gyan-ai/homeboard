# 0010: Handwriting font for typed signatures, and test tooling for PDFs and accessibility

| Field | Value |
|---|---|
| Status | accepted |
| Acceptance | Accepted by the human, 2026-12-12 |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S3-003 (typed preview, axe check), S3-007 (PDF text tests), S3-009, S3-010 (axe), S3-011 (certificate page shows the typed signature), S3-014 (Playwright axe scans) |

## Context
Sprint 3 needs three things `tech-stack.md` does not list:

1. **A handwriting-style font.** S3-003 AC10 requires a live "handwriting-style preview" of a typed signature, and S3-011 AC1 requires the typed name "in a handwriting-style font" on the PDF certificate page. Browsers have no reliable cursive font across iOS, Android and Windows, and xhtml2pdf only ships the PDF base-14 fonts (Helvetica, Times, Courier), none of them cursive. The same font must be used in both places so the PDF matches what the signer saw.
2. **PDF text extraction in tests.** S3-007 AC7 and S3-011 AC1/AC8 test PDFs by extracting their text ("finds the organization name, number, title…", "contains no cost"). The tech stack lists xhtml2pdf for generation but no reader.
3. **Automated accessibility checks.** S3-003 AC12, S3-007 AC4, S3-009 AC9, S3-010 AC12 and S3-014 AC3/AC5 require "zero axe violations". No axe tooling exists yet; Sprint 5 (S5-015) will reuse it for the portals.

Body text in PDFs stays on the built-in Helvetica: its WinAnsi encoding covers the S3-007 AC8 sample ("José Muñoz & Sons, “Kitchen” – Phase 1"), so no body font is added.

## Options considered
**Font**
1. **Self-host one OFL-licensed handwriting font (Dancing Script, regular weight)**, about 60 KB as WOFF2 for the browser and about 130 KB as TTF for xhtml2pdf (`@font-face` in the PDF stylesheet). Pros: identical look on screen and in the PDF; no third-party request (keeps the CSP `font-src 'self'`); open licence. Cons: two binary assets to keep in the repo, plus the OFL licence text.
2. **Load it from Google Fonts.** Cons: a third-party request on the client signing page (privacy, CSP change), and the PDF still needs a local TTF.
3. **Use the browser's `cursive` generic family and italic Helvetica in the PDF.** Pros: nothing added. Cons: looks different on every device (Comic Sans on Windows), does not match the PDF, fails the "handwriting-style" wording.

**PDF text extraction (test only)**
1. **`pypdf`** (BSD, pure Python). It is already installed transitively by xhtml2pdf, so declaring it in the `dev` group adds nothing new to the image; tests call `PdfReader(...).pages[i].extract_text()`. Pros: no new code in the runtime bundle. Cons: none material.
2. **`pdfminer.six`.** Cons: a second PDF library for the same job.

**Accessibility checks (test only)**
1. **`axe-core` via `vitest-axe`** for component tests, and **`@axe-core/playwright`** for end-to-end scans. Both are devDependencies (MPL-2.0 for axe-core, used unmodified). Pros: the industry-standard rule set the ACs name; runs in the existing Vitest and Playwright containers. Cons: jsdom cannot compute colour contrast, so contrast is only checked in Playwright.
2. **Manual audits only.** Cons: not repeatable; the ACs say "an axe check".

## Decision
- Add the **Dancing Script** font (OFL) as `frontend/src/assets/fonts/DancingScript-Regular.woff2` and `backend/app/templates/pdf/fonts/DancingScript-Regular.ttf`, with `OFL.txt` beside each. It is used only for typed signatures.
- Add **`pypdf`** to the backend `dev` dependency group (tests only).
- Add **`axe-core`**, **`vitest-axe`** and **`@axe-core/playwright`** as frontend/e2e devDependencies.

**If rejected:** typed signatures render in the platform `cursive` family on screen and in Helvetica Oblique in the PDF (the product manager would relax the "handwriting-style" wording in S3-003 AC10 and S3-011 AC1); PDF tests would have to assert on bytes, which is fragile; accessibility ACs would be checked manually and recorded in Test evidence.

## Consequences
- No change to the runtime Python bundle; the frontend bundle grows by one lazily used font file.
- `tech-stack.md` changes, applied only after acceptance:
  - §2 Testing row: "**Vitest + React Testing Library** (+ `vitest-axe`), **Playwright** (+ `@axe-core/playwright`) for end-to-end".
  - §3 Testing row: add "`pypdf` for PDF assertions".
  - §2 Signatures row: "**signature_pad**; typed signatures use the self-hosted Dancing Script font (OFL), also embedded in signature PDFs".
