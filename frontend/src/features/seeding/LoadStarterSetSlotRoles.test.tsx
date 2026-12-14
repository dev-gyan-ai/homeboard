import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { LoadStarterSetSlot } from "./LoadStarterSetSlot";

const perms = vi.hoisted(() => ({ list: [] as string[] }));

vi.mock("@/features/orgs/hooks", () => ({
  usePermission: (perm: string) => perms.list.includes(perm),
  useAnyPermission: (...wanted: string[]) => wanted.some((perm) => perms.list.includes(perm)),
}));
vi.mock("@tanstack/react-router", () => ({
  Link: ({ to, children }: { to: string; children: React.ReactNode }) => (
    <a href={to}>{children}</a>
  ),
}));

describe("LoadStarterSetSlot for other roles (S2-012 AC5, AC10)", () => {
  it("renders nothing for a field user", () => {
    perms.list = ["app.access", "tasks.manage"];
    const { container } = render(<LoadStarterSetSlot context="items" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders the explanation for a role that can see the catalog but not manage the org", () => {
    perms.list = ["app.access", "financials.view"];
    render(<LoadStarterSetSlot context="templates" />);
    expect(screen.getByText("Ask the owner to load the starter set.")).toBeInTheDocument();
  });
});
