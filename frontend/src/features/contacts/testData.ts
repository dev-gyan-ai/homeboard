import type { Contact } from "./queries";

export function makeContact(overrides: Partial<Contact> = {}): Contact {
  return {
    id: "0198f0a0-0000-7000-8000-00000000c001",
    type: "client",
    name: "Dana Homeowner",
    company: null,
    display_name: "Dana Homeowner",
    email: "dana@example.com",
    phone: "(555) 010-2000",
    trade: null,
    address: null,
    notes: null,
    archived: false,
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

export const page = (items: Contact[], next_cursor: string | null = null) => ({
  items,
  next_cursor,
});
