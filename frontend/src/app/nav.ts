import type { LinkProps } from "@tanstack/react-router";
import {
  BookOpenIcon,
  Building2Icon,
  CalculatorIcon,
  ContactIcon,
  FolderKanbanIcon,
  LayoutDashboardIcon,
  TargetIcon,
  UserRoundIcon,
  type LucideIcon,
} from "lucide-react";
import { ESTIMATES_AREA, CATALOG_AREA } from "@/features/estimates/perms";
import { PERM, type Perm } from "@/features/orgs/perms";

export type NavItem = {
  label: string;
  to: NonNullable<LinkProps["to"]>;
  icon: LucideIcon;
  /** Shown when the role holds at least one of these; null means every builder user. */
  anyOf: readonly Perm[] | null;
  /** Active only on this exact path (the dashboard at "/"). */
  exact?: boolean;
};

/**
 * The builder app's main areas (S1-001 AC1), in order. Frozen after S1-001: module
 * sub-navigation lives inside each module's own pages.
 */
export const NAV_ITEMS: readonly NavItem[] = [
  { label: "Dashboard", to: "/", icon: LayoutDashboardIcon, anyOf: null, exact: true },
  { label: "Leads", to: "/leads", icon: TargetIcon, anyOf: [PERM.LEADS_MANAGE] },
  { label: "Contacts", to: "/contacts", icon: ContactIcon, anyOf: [PERM.CONTACTS_MANAGE] },
  {
    label: "Projects",
    to: "/projects",
    icon: FolderKanbanIcon,
    anyOf: [PERM.PROJECTS_VIEW_ALL, PERM.PROJECTS_VIEW_ASSIGNED],
  },
  { label: "Estimates", to: "/estimates", icon: CalculatorIcon, anyOf: ESTIMATES_AREA },
  { label: "Catalog", to: "/catalog", icon: BookOpenIcon, anyOf: CATALOG_AREA },
];

/**
 * Settings entries, listed below the main areas (S1-001 AC11). Company settings are readable by
 * every builder user; only `org.manage` can change them.
 */
export const SETTINGS_NAV_ITEMS: readonly NavItem[] = [
  { label: "Company", to: "/settings/company", icon: Building2Icon, anyOf: null },
  // S0-008: the signed-in user's own sign-in methods and password; every user.
  { label: "Account settings", to: "/settings/account", icon: UserRoundIcon, anyOf: null },
];
