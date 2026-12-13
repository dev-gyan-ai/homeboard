import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { makeLine } from "../testData";
import { LineOptionsSlot } from "./LineOptionsSlot";

describe("LineOptionsSlot", () => {
  it("changes the type with a 44 px native select (AC1, AC10)", async () => {
    const onChange = vi.fn();
    render(<LineOptionsSlot line={makeLine()} editable onChange={onChange} />);
    const select = screen.getByLabelText("Line type");
    expect(select.tagName).toBe("SELECT");
    expect(select.className).toContain("min-h-11");
    await userEvent.selectOptions(select, "allowance");
    expect(onChange).toHaveBeenCalledWith({ line_type: "allowance" });
  });

  it("toggles taxable with a 44 px switch (AC5, AC10)", async () => {
    const onChange = vi.fn();
    render(<LineOptionsSlot line={makeLine({ is_taxable: true })} editable onChange={onChange} />);
    expect(screen.getByRole("switch", { name: "Taxable" })).toBeChecked();
    expect(screen.getByText("Taxable").closest("label")?.className).toContain("min-h-11");
    await userEvent.click(screen.getByRole("switch", { name: "Taxable" }));
    expect(onChange).toHaveBeenCalledWith({ is_taxable: false });
  });

  it("shows Include in total only on optional lines (AC3)", async () => {
    const onChange = vi.fn();
    const { rerender } = render(<LineOptionsSlot line={makeLine()} editable onChange={onChange} />);
    expect(screen.queryByRole("switch", { name: "Include in total" })).toBeNull();
    rerender(
      <LineOptionsSlot
        line={makeLine({ line_type: "optional", is_included: false })}
        editable
        onChange={onChange}
      />,
    );
    const toggle = screen.getByRole("switch", { name: "Include in total" });
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    expect(onChange).toHaveBeenCalledWith({ is_included: true });
  });

  it("saves Alternate to on blur, up to 200 characters (AC4)", async () => {
    const onChange = vi.fn();
    render(
      <LineOptionsSlot line={makeLine({ line_type: "alternate" })} editable onChange={onChange} />,
    );
    const input = screen.getByLabelText("Alternate to");
    expect(input).toHaveAttribute("maxlength", "200");
    await userEvent.type(input, "Oak flooring");
    expect(onChange).not.toHaveBeenCalled();
    await userEvent.tab();
    expect(onChange).toHaveBeenCalledWith({ alternate_to: "Oak flooring" });
  });

  it("hides Alternate to on other types", () => {
    render(<LineOptionsSlot line={makeLine()} editable onChange={vi.fn()} />);
    expect(screen.queryByLabelText("Alternate to")).toBeNull();
  });

  it("is read-only text when not editable (AC8)", () => {
    render(
      <LineOptionsSlot
        line={makeLine({ line_type: "optional", is_included: true, is_taxable: false })}
        editable={false}
        onChange={vi.fn()}
      />,
    );
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByText("Type: Optional")).toBeInTheDocument();
    expect(screen.getByText("Not taxable")).toBeInTheDocument();
    expect(screen.getByText("Included in total")).toBeInTheDocument();
  });

  it("clears Alternate to by sending null when emptied and blurred (review A4)", async () => {
    const onChange = vi.fn();
    render(
      <LineOptionsSlot
        line={makeLine({ line_type: "alternate", alternate_to: "Oak flooring" })}
        editable
        onChange={onChange}
      />,
    );
    await userEvent.clear(screen.getByLabelText("Alternate to"));
    await userEvent.tab();
    expect(onChange).toHaveBeenCalledWith({ alternate_to: null });
  });
});
