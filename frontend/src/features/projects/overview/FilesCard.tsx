import { Link } from "@tanstack/react-router";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/** A link to the Files tab (AC6). No file data is read here. */
export function FilesCard({ projectId }: { projectId: string }) {
  return (
    <Card aria-label="Files">
      <CardHeader>
        <CardTitle className="text-base">Files</CardTitle>
      </CardHeader>
      <CardContent>
        <Link
          to="/projects/$projectId/files"
          params={{ projectId }}
          className="inline-flex min-h-11 items-center font-medium text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
        >
          Open project files
        </Link>
      </CardContent>
    </Card>
  );
}
