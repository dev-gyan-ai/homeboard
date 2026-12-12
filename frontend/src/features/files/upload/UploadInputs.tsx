import { useCallback, useRef, type ChangeEvent, type ReactNode } from "react";
import { ACCEPT_ATTRIBUTE } from "../types";
import { UploadPickerContext, type PickSource } from "./uploadPicker";
import { useUploadQueue } from "./uploadQueue";

/**
 * The Files tab's three hidden file inputs (S1-011 AC1, AC11): any allowed file, the camera
 * (`capture="environment"`) and the photo library. Every Upload button opens one of them
 * through `useUploadPicker()`; picked files go to the upload queue.
 */
export function UploadInputs({
  projectId,
  folderId,
  children,
}: {
  projectId: string;
  folderId: string | undefined;
  children: ReactNode;
}) {
  const { enqueue } = useUploadQueue();
  const files = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const library = useRef<HTMLInputElement>(null);

  const pick = useCallback((source: PickSource) => {
    const input = { files, camera, library }[source].current;
    input?.click();
  }, []);

  const onChange = (event: ChangeEvent<HTMLInputElement>) => {
    const picked = Array.from(event.target.files ?? []);
    // Clear it, so picking the same file again still fires a change.
    event.target.value = "";
    if (picked.length > 0) enqueue(picked, { projectId, folderId });
  };

  return (
    <UploadPickerContext.Provider value={pick}>
      <input
        ref={files}
        type="file"
        multiple
        accept={ACCEPT_ATTRIBUTE}
        hidden
        aria-label="Choose files to upload"
        onChange={onChange}
      />
      <input
        ref={camera}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        aria-label="Take a photo to upload"
        onChange={onChange}
      />
      <input
        ref={library}
        type="file"
        multiple
        accept="image/*"
        hidden
        aria-label="Choose photos to upload"
        onChange={onChange}
      />
      {children}
    </UploadPickerContext.Provider>
  );
}
