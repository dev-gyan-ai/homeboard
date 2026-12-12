import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import { setActiveOrgId } from "@/features/orgs/activeOrg";
import { adoptSession } from "./magicLink";
import { meQuery } from "./meQuery";
import { setSignedInUserId } from "./signedInUser";

export function useSignIn() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: { email: string; password: string }) =>
      unwrapJson(await api.POST("/api/v1/auth/sign-in", { body })),
    onSuccess: (me) => {
      adoptSession(queryClient, me);
    },
  });
}

export function useSignUp() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: { name: string; email: string; password: string }) =>
      unwrapJson(await api.POST("/api/v1/auth/sign-up", { body })),
    onSuccess: async (data) => {
      // The sign-up response carries no user: refetch /me so the guard sees the new session.
      if (data.status === "signed_in") {
        await queryClient.query({ ...meQuery, staleTime: 0 });
      }
    },
  });
}

export function useSignOut() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      unwrap(await api.POST("/api/v1/auth/sign-out"));
    },
    onSettled: () => {
      // The next person on this device must not inherit this user's company selection.
      setActiveOrgId(null);
      setSignedInUserId(null);
      queryClient.clear();
      queryClient.setQueryData(meQuery.queryKey, null);
    },
  });
}

export function useForgotPassword() {
  return useMutation({
    mutationFn: async (body: { email: string }) => {
      unwrap(await api.POST("/api/v1/auth/password/forgot", { body }));
    },
  });
}

export function useResetPassword() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: { token: string; new_password: string }) => {
      unwrap(await api.POST("/api/v1/auth/password/reset", { body }));
    },
    // The server revokes every session of this user, including one in this browser.
    onSuccess: () => {
      queryClient.setQueryData(meQuery.queryKey, null);
    },
  });
}

export function useVerifyEmail() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: { token: string }) => {
      unwrap(await api.POST("/api/v1/auth/email/verify", { body }));
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: meQuery.queryKey });
    },
  });
}

export function useResendVerification() {
  return useMutation({
    mutationFn: async () => {
      unwrap(await api.POST("/api/v1/auth/email/verify/resend"));
    },
  });
}
