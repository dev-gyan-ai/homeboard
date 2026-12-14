import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { WORKED_TOTALS } from "../testData";
import { TotalsExtrasSlot } from "./TotalsExtrasSlot";

describe("TotalsExtrasSlot", () => {
  it("shows no rows when everything is zero (AC7, AC11)", () => {
    const { container } = render(<TotalsExtrasSlot totals={WORKED_TOTALS} taxRatePct="0.00" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows Includes allowances (AC2)", () => {
    render(
      <TotalsExtrasSlot
        totals={{ ...WORKED_TOTALS, allowance_subtotal: "2500.00" }}
        taxRatePct="0.00"
      />,
    );
    expect(screen.getByText("Includes allowances")).toBeInTheDocument();
    expect(screen.getByText("$2,500.00")).toBeInTheDocument();
    expect(screen.queryByText(/^Tax at/)).toBeNull();
  });

  it("shows tax with the rate and taxable subtotal, as in the worked example (AC5, AC6)", () => {
    render(
      <TotalsExtrasSlot
        totals={{ ...WORKED_TOTALS, taxable_subtotal: "1100.00", tax: "90.75" }}
        taxRatePct="8.25"
      />,
    );
    expect(screen.getByText("Tax at 8.25% (on $1,100.00)")).toBeInTheDocument();
    expect(screen.getByText("$90.75")).toBeInTheDocument();
  });

  it("shows tax of 0.00 when the rate is set but nothing is taxable (AC11)", () => {
    render(<TotalsExtrasSlot totals={WORKED_TOTALS} taxRatePct="5.00" />);
    expect(screen.getByText(/^Tax at 5.00%/)).toBeInTheDocument();
  });

  it("shows optional and alternates totals outside the grand total (AC3, AC4)", () => {
    render(
      <TotalsExtrasSlot
        totals={{ ...WORKED_TOTALS, optional_total: "300.00", alternates_total: "450.00" }}
        taxRatePct="0.00"
      />,
    );
    expect(screen.getByText("Optional total (not included)")).toBeInTheDocument();
    expect(screen.getByText("$300.00")).toBeInTheDocument();
    expect(screen.getByText("Alternates total")).toBeInTheDocument();
    expect(screen.getByText("$450.00")).toBeInTheDocument();
  });
});
