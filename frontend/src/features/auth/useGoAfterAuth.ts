import { useRouter } from "@tanstack/react-router";
import { safeRedirect } from "./redirect";

/** Returns a function that sends the user to the page they originally asked for. */
export function useGoAfterAuth(redirect: string | undefined) {
  const router = useRouter();
  return () => {
    router.history.push(safeRedirect(redirect));
  };
}
