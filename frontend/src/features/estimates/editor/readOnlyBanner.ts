import type { Estimate } from "../header/queries";

/** Why the sheet can't be changed, in plain words (S2-006 AC8). Null when it can. */
export function readOnlyBanner(estimate: Estimate): string | null {
  switch (estimate.status) {
    case "sent":
      return "This estimate is Sent. Create a new version to change it.";
    case "accepted":
      return "This estimate is Accepted. Create a new version to change it.";
    case "superseded":
      return "This estimate is Superseded by a newer version. Open the latest version to change it.";
    case "draft":
      return estimate.editable ? null : "Read-only: you can view this estimate but not change it.";
  }
}
