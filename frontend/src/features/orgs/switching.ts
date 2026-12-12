import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { meQuery } from "@/features/auth/meQuery";
import { safeRedirect } from "@/features/auth/redirect";
import { useSwitchOrganization } from "./hooks";

/** Plain wording for a failed switch. */
export function switchErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 404) {
    return "That company is no longer available to you.";
  }
  return "We couldn't switch companies. Please try again.";
}

/** Navigation after a switch: a failure there is shown by the route's own error screen. */
function background(task: () => Promise<unknown>): void {
  task().catch(() => undefined);
}

/**
 * Switch, then go to `to` (a same-origin path) with the guard re-run for the new organization.
 * On a 404 the membership is gone: refresh /me so the list stops offering it.
 */
export function useSwitchAndGo() {
  const switchOrg = useSwitchOrganization();
  const router = useRouter();
  const queryClient = useQueryClient();

  const go = (organizationId: string, to: string | undefined, onDone?: () => void) => {
    switchOrg.mutate(organizationId, {
      onSuccess: () => {
        onDone?.();
        background(async () => {
          await router.navigate({ href: safeRedirect(to), replace: true });
          await router.invalidate();
        });
      },
      onError: (err) => {
        toast.error(switchErrorMessage(err));
        if (err instanceof ApiError && err.status === 404) {
          background(async () => {
            await queryClient.query({ ...meQuery, staleTime: 0 });
            await router.invalidate();
          });
        }
      },
    });
  };

  return { go, isPending: switchOrg.isPending, pendingId: switchOrg.variables };
}
