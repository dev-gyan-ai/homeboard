import { vi } from "vitest";
import type { ProjectOverviewData } from "@/features/projects/overview/api";
import type { Project } from "@/features/projects/options";
import { DESKTOP_QUERY } from "@/lib/useMediaQuery";

export const projectId = "0198f0a0-0000-7000-8000-00000000f001";

/** A project as the API returns it to a role with `financials.view`. */
export function makeProject(overrides: Partial<Project> = {}): Project {
  return {
    id: projectId,
    number: "P-0001",
    name: "Oak Street kitchen",
    address: { street: "12 Oak St", city: "Springfield", state: "IL", postal_code: "62701" },
    contract_type: "fixed_price",
    contract_value: "125000.50",
    start_date: "2027-03-01",
    projected_completion_date: "2027-06-30",
    status: "pre_construction",
    status_changed_at: "2026-12-12T10:00:00Z",
    created_at: "2026-12-12T10:00:00Z",
    people: {
      team: [{ id: "0198f0a0-0000-7000-8000-000000000001", name: "Ada Builder" }],
      client_names: [],
    },
    ...overrides,
  };
}

/** The same project as a role without `financials.view` receives it: the key is absent (AC9). */
export function withoutMoney(project: Project): Project {
  const copy: Partial<Project> = { ...project };
  delete copy.contract_value;
  return copy as Project;
}

/** Pretend the screen is at least `md` wide (desktop) or narrower (phone). */
export function setViewport(kind: "desktop" | "phone") {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: kind === "desktop" && query === DESKTOP_QUERY,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(() => false),
    })),
  );
}

/** The job dashboard payload (S1-010) for a project, with an in-progress timeline by default. */
export function makeOverview(
  project: Project,
  overrides: Partial<ProjectOverviewData> = {},
): ProjectOverviewData {
  return {
    project,
    people: { team: [], clients: [] },
    manager: {
      user_id: "0198f0a0-0000-7000-8000-000000000001",
      name: "Ada Builder",
      role: "owner",
      is_former_member: false,
    },
    timeline: {
      org_today: "2027-02-01",
      state: "not_started",
      days_until_start: 28,
      days_remaining: 149,
      overdue_days: null,
    },
    ...overrides,
  };
}
