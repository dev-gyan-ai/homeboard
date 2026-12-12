import { useState } from "react";
import { useNavigate } from "@tanstack/react-router";
import { ArchiveIcon, PencilIcon } from "lucide-react";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { useArchiveProject } from "./api";
import type { Project } from "./options";
import { ProjectFormDialog } from "./ProjectFormDialog";

/**
 * Edit and Archive for one project (AC6, AC7), only for `projects.manage`. Two plain buttons
 * rather than a menu: fewer taps one-handed. Archive asks first. Reused by S1-010.
 */
export function ProjectActionsMenu({ project }: { project: Project }) {
  const canManage = usePermission(PERM.PROJECTS_MANAGE);
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [archiveError, setArchiveError] = useState<string | null>(null);
  const archive = useArchiveProject(project.id);
  const navigate = useNavigate();

  if (!canManage) return null;

  const onArchive = () => {
    setArchiveError(null);
    archive.mutate(undefined, {
      onSuccess: () => {
        setConfirming(false);
        toast.success(`${project.name} archived.`);
        void navigate({ to: "/projects" });
      },
      onError: (err) => {
        if (err instanceof ApiError && err.status === 403) {
          setArchiveError("You don't have permission to archive this project.");
        } else if (err instanceof ApiError && err.status === 404) {
          setArchiveError("This project no longer exists. It may already be archived.");
        } else {
          setArchiveError("We couldn't archive the project. Please try again.");
        }
      },
    });
  };

  return (
    <div className="flex flex-wrap gap-2">
      <Button
        type="button"
        variant="outline"
        className="flex-1 sm:flex-none"
        onClick={() => {
          setEditing(true);
        }}
      >
        <PencilIcon aria-hidden="true" />
        Edit
      </Button>
      <Button
        type="button"
        variant="outline"
        className="flex-1 sm:flex-none"
        onClick={() => {
          setArchiveError(null);
          setConfirming(true);
        }}
      >
        <ArchiveIcon aria-hidden="true" />
        Archive
      </Button>
      {editing ? (
        <ProjectFormDialog
          project={project}
          onClose={() => {
            setEditing(false);
          }}
        />
      ) : null}
      <AlertDialog
        open={confirming}
        onOpenChange={(open) => {
          if (!archive.isPending) setConfirming(open);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Archive {project.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              It will disappear from your project lists. Nothing is deleted.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {archiveError ? (
            <Alert variant="destructive">
              <AlertDescription>{archiveError}</AlertDescription>
            </Alert>
          ) : null}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={archive.isPending}>Cancel</AlertDialogCancel>
            {/* A plain button, so the dialog stays open to show an error. */}
            <Button
              type="button"
              variant="destructive"
              onClick={onArchive}
              disabled={archive.isPending}
            >
              {archive.isPending ? "Archiving…" : "Archive project"}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
