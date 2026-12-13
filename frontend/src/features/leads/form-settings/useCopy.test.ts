import { act, renderHook } from "@testing-library/react";
import { toast } from "sonner";
import { vi } from "vitest";
import { MANUAL_COPY_MESSAGE, selectText, useCopy } from "./useCopy";

vi.mock("sonner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("sonner")>();
  return { ...actual, toast: { success: vi.fn(), error: vi.fn() } };
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("useCopy (S1-007 AC2)", () => {
  it("puts the exact text on the clipboard and confirms", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const { result } = renderHook(() => useCopy());
    await act(() => result.current.copy("link", "https://x.test/f/abc", null));
    expect(writeText).toHaveBeenCalledWith("https://x.test/f/abc");
    expect(toast.success).toHaveBeenCalledWith("Copied");
    expect(result.current.manualFor).toBeNull();
  });

  it("selects the text and asks for a manual copy when the clipboard rejects", async () => {
    vi.stubGlobal("navigator", {
      clipboard: { writeText: vi.fn().mockRejectedValue(new Error("denied")) },
    });
    const input = document.createElement("input");
    input.value = "https://x.test/f/abc";
    document.body.append(input);
    const select = vi.spyOn(input, "select");
    const { result } = renderHook(() => useCopy());
    await act(() => result.current.copy("link", input.value, input));
    expect(select).toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();
    expect(result.current.manualFor).toBe("link");
    expect(MANUAL_COPY_MESSAGE).toContain("Ctrl+C");
    input.remove();
  });

  it("falls back to manual copy when there is no clipboard API", async () => {
    vi.stubGlobal("navigator", {});
    const { result } = renderHook(() => useCopy());
    await act(() => result.current.copy("snippet", "x", null));
    expect(result.current.manualFor).toBe("snippet");
  });

  it("selects the contents of a non-input element", () => {
    const pre = document.createElement("pre");
    pre.textContent = "<iframe></iframe>";
    document.body.append(pre);
    selectText(pre);
    expect(window.getSelection()?.toString()).toBe("<iframe></iframe>");
    pre.remove();
  });
});
