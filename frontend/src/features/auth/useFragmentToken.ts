import { useEffect, useState } from "react";

// The token is removed from the address bar while it is read, before any child effect can fire
// the API call. React may run a state initializer twice (StrictMode), so the first read is kept
// here for the second one, and dropped when the page unmounts.
let stash: { pathname: string; token: string } | undefined;

function readAndStripToken(): string | undefined {
  const { pathname, search, hash } = globalThis.location;
  const token = new URLSearchParams(hash.replace(/^#/, "")).get("token");
  if (token) {
    stash = { pathname, token };
    globalThis.history.replaceState(globalThis.history.state, "", pathname + search);
  }
  return stash?.pathname === pathname ? stash.token : undefined;
}

/** Reads `#token=...` once and strips it from the URL with history.replaceState. */
export function useFragmentToken(): string | undefined {
  const [token] = useState(readAndStripToken);
  useEffect(
    () => () => {
      stash = undefined;
    },
    [],
  );
  return token;
}
