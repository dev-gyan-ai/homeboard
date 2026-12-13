import type { LeadFormSettings } from "./queries";

export const FORMS = "GET /api/v1/lead-forms";
export const FORM_ID = "0198f0a0-0000-7000-8000-00000000f001";
export const PATCH_FORM = "PATCH /api/v1/lead-forms/" + FORM_ID;
export const ROTATE_FORM = "POST /api/v1/lead-forms/" + FORM_ID + "/rotate-key";

export function makeForm(overrides: Partial<LeadFormSettings> = {}): LeadFormSettings {
  const url = "https://app.example.test/f/AbCdEfGhIjKlMnOpQrStUv";
  return {
    id: FORM_ID,
    enabled: true,
    public_url: url,
    embed_snippet:
      `<iframe src="${url}" title="Contact Acme" style="width:100%;max-width:640px;height:820px;border:0" loading="lazy"></iframe>\n` +
      `<p><a href="${url}" target="_blank" rel="noopener">Can't see the form? Open it here.</a></p>`,
    key_rotated_at: null,
    updated_at: "2026-12-12T10:00:00Z",
    ...overrides,
  };
}
