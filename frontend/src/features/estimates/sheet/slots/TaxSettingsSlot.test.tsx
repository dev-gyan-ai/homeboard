import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { TaxSettingsSlot } from "./TaxSettingsSlot";

describe("TaxSettingsSlot", () => {
  it("saves a changed rate on blur (AC5)", async () => {
    const onChange = vi.fn();
    render(<TaxSettingsSlot taxRatePct="0.00" editable onChange={onChange} />);
    const input = screen.getByLabelText("Tax rate");
    await userEvent.clear(input);
    await userEvent.type(input, "8.25");
    expect(onChange).not.toHaveBeenCalled();
    await userEvent.tab();
    expect(onChange).toHaveBeenCalledWith("8.25");
  });

  it("saves on Enter and not when unchanged", async () => {
    const onChange = vi.fn();
    render(<TaxSettingsSlot taxRatePct="8.25" editable onChange={onChange} />);
    const input = screen.getByLabelText("Tax rate");
    await userEvent.click(input);
    await userEvent.tab();
    expect(onChange).not.toHaveBeenCalled();
    await userEvent.clear(input);
    await userEvent.type(input, "7{Enter}");
    expect(onChange).toHaveBeenCalledWith("7");
  });

  it("refuses more than 2 decimals and does not save an empty value", async () => {
    const onChange = vi.fn();
    render(<TaxSettingsSlot taxRatePct="8.25" editable onChange={onChange} />);
    const input = screen.getByLabelText("Tax rate");
    await userEvent.clear(input);
    await userEvent.tab();
    expect(onChange).not.toHaveBeenCalled();
    await userEvent.type(input, "1.234");
    expect(input).toHaveValue("1.23");
  });

  it("is read-only text when not editable (AC8)", () => {
    render(<TaxSettingsSlot taxRatePct="8.25" editable={false} onChange={vi.fn()} />);
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.getByText("8.25%")).toBeInTheDocument();
  });
});
