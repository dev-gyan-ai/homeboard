import { vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import { getActiveOrgId, setActiveOrgId } from "@/features/orgs/activeOrg";
import { orgA } from "@/test/orgs";
import { testMe } from "@/test/render";
import { adoptSession } from "./magicLink";
import {
  SIGNED_IN_USER_KEY,
  getStoredUserId,
  installSignedInUserSync,
  setSignedInUserId,
} from "./signedInUser";

const otherMe = { ...testMe, user: { ...testMe.user, id: "0198f0a0-0000-7000-8000-000000000099" } };

describe("adoptSession with the device's stored user", () => {
  it("clears the org and all queries when the stored user differs and me is not cached", () => {
    const queryClient = new QueryClient();
    setSignedInUserId(testMe.user.id);
    setActiveOrgId(orgA.id);
    queryClient.setQueryData(["org", orgA.id, "secret"], "previous user's data");
    adoptSession(queryClient, otherMe);
    expect(queryClient.getQueryData(["org", orgA.id, "secret"])).toBeUndefined();
    expect(getActiveOrgId()).toBeNull();
    expect(getStoredUserId()).toBe(otherMe.user.id);
  });

  it("keeps the org and data when the same user signs in again", () => {
    const queryClient = new QueryClient();
    setSignedInUserId(testMe.user.id);
    setActiveOrgId(orgA.id);
    queryClient.setQueryData(["org", orgA.id, "data"], "kept");
    adoptSession(queryClient, testMe);
    expect(queryClient.getQueryData(["org", orgA.id, "data"])).toBe("kept");
    expect(getActiveOrgId()).toBe(orgA.id);
  });

  it("records the user on a first sign-in without clearing anything", () => {
    const queryClient = new QueryClient();
    setActiveOrgId(orgA.id);
    adoptSession(queryClient, testMe);
    expect(getStoredUserId()).toBe(testMe.user.id);
    expect(getActiveOrgId()).toBe(orgA.id);
  });
});

describe("installSignedInUserSync", () => {
  it("reloads when another tab changes or clears the user, but not for unrelated keys", () => {
    const reload = vi.fn();
    const uninstall = installSignedInUserSync(reload);
    setSignedInUserId(testMe.user.id);
    window.dispatchEvent(new StorageEvent("storage", { key: "other", newValue: "x" }));
    window.dispatchEvent(
      new StorageEvent("storage", { key: SIGNED_IN_USER_KEY, newValue: testMe.user.id }),
    );
    expect(reload).not.toHaveBeenCalled();
    window.dispatchEvent(
      new StorageEvent("storage", { key: SIGNED_IN_USER_KEY, newValue: otherMe.user.id }),
    );
    expect(reload).toHaveBeenCalledTimes(1);
    window.dispatchEvent(new StorageEvent("storage", { key: SIGNED_IN_USER_KEY, newValue: null }));
    expect(reload).toHaveBeenCalledTimes(2);
    uninstall();
  });

  it("does not reload a tab with no signed-in user", () => {
    const reload = vi.fn();
    const uninstall = installSignedInUserSync(reload);
    window.dispatchEvent(
      new StorageEvent("storage", { key: SIGNED_IN_USER_KEY, newValue: otherMe.user.id }),
    );
    expect(reload).not.toHaveBeenCalled();
    uninstall();
  });
});
