import type { FileOut } from "../types";
import { SharingBadges } from "./SharingBadges";

/** Sharing badges on a file row (S1-012 AC5): one for each flag that is on. */
export function FileBadges({ file }: { file: FileOut }) {
  return (
    <SharingBadges visibleToClient={file.visible_to_client} visibleToSubs={file.visible_to_subs} />
  );
}
