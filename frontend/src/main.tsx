import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { AppErrorBoundary } from "@/components/AppErrorBoundary";
import { installSessionExpiredHandler } from "@/features/auth/sessionExpired";
import { installSignedInUserSync } from "@/features/auth/signedInUser";
import { installActiveOrgSync } from "@/features/orgs/activeOrg";
import { initSentry } from "@/lib/sentry";
import { createAppRouter } from "./router";
import "./styles/globals.css";

initSentry();

const queryClient = new QueryClient();
const router = createAppRouter(queryClient);

installSessionExpiredHandler(router, queryClient);
installActiveOrgSync();
installSignedInUserSync();

const root = document.getElementById("root");
if (!root) throw new Error("Missing #root element");

createRoot(root).render(
  <StrictMode>
    <AppErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </AppErrorBoundary>
  </StrictMode>,
);
