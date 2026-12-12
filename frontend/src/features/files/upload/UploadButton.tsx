import { CameraIcon, FolderOpenIcon, ImagesIcon, UploadIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { TOUCH_QUERY, useMediaQuery } from "@/lib/useMediaQuery";
import { cn } from "@/lib/utils";
import { useUploadPicker } from "./uploadPicker";

/**
 * "Upload" (S1-011 AC1, AC11). With a mouse it opens the file picker; on a touch screen it
 * offers "Take photo", "Choose from library" and "Choose files". `floating` pins it to the
 * bottom-right below `md` (56 px, within thumb reach) and puts it inline from `md` up.
 */
export function UploadButton({
  floating = false,
  label = "Upload",
}: {
  floating?: boolean;
  label?: string;
}) {
  const pick = useUploadPicker();
  const touch = useMediaQuery(TOUCH_QUERY);
  const className = cn(
    floating &&
      "fixed right-4 bottom-[max(1rem,env(safe-area-inset-bottom))] z-40 h-14 rounded-full px-6 shadow-lg md:static md:h-11 md:rounded-md md:px-4 md:shadow-none",
  );
  const content = (
    <>
      <UploadIcon aria-hidden="true" />
      {label}
    </>
  );

  if (!touch) {
    return (
      <Button
        type="button"
        className={className}
        onClick={() => {
          pick("files");
        }}
      >
        {content}
      </Button>
    );
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button type="button" className={className}>
          {content}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" side={floating ? "top" : "bottom"}>
        <DropdownMenuItem
          onSelect={() => {
            pick("camera");
          }}
        >
          <CameraIcon aria-hidden="true" />
          Take photo
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={() => {
            pick("library");
          }}
        >
          <ImagesIcon aria-hidden="true" />
          Choose from library
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={() => {
            pick("files");
          }}
        >
          <FolderOpenIcon aria-hidden="true" />
          Choose files
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
