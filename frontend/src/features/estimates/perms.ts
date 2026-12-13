import { PERM } from "@/features/orgs/perms";

/**
 * Who may open the estimates area (S2-001). No new permission: reading uses `financials.view`,
 * writing uses `estimates.manage`. The server enforces both; this only hides UI.
 */
export const ESTIMATES_AREA = [PERM.ESTIMATES_MANAGE, PERM.FINANCIALS_VIEW] as const;

/** Who may open the catalog (cost codes, items, starter sets). Writing needs `catalog.manage`. */
export const CATALOG_AREA = [PERM.FINANCIALS_VIEW, PERM.CATALOG_MANAGE] as const;
