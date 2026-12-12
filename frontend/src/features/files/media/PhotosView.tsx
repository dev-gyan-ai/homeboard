/** S1-013 turns this on and fills in the photo grid; until then the List/Photos toggle is hidden. */
export const PHOTOS_VIEW_ENABLED: boolean = false;

/** S1-013 slot: the photos grid of a project (or folder). */
export const PhotosView: (props: {
  projectId: string;
  folderId: string | undefined;
}) => null = () => null;
