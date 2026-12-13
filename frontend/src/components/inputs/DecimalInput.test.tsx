import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MoneyInput } from "./MoneyInput";
import { PercentInput } from "./PercentInput";
import { QuantityInput } from "./QuantityInput";

function Harness({
  Component,
  onValue,
}: {
  Component: typeof MoneyInput;
  onValue?: (value: string) => void;
}) {
  const [value, setValue] = useState("");
  return (
    <Component
      label="Amount"
      value={value}
      onChange={(next) => {
        setValue(next);
        onValue?.(next);
      }}
    />
  );
}

describe("DecimalInput and its wrappers (S2-001 AC9)", () => {
  it.each([
    ["money", MoneyInput],
    ["percent", PercentInput],
    ["quantity", QuantityInput],
  ])("%s: numeric keypad, 44 px tall, labelled", (_name, Component) => {
    render(<Harness Component={Component} />);
    const input = screen.getByLabelText("Amount");
    expect(input).toHaveAttribute("inputmode", "decimal");
    expect(input).toHaveAttribute("type", "text");
    expect(input).toHaveClass("h-11");
  });

  it("refuses a 3rd money decimal and a minus sign; the value is a string", async () => {
    const user = userEvent.setup();
    const seen: unknown[] = [];
    render(<Harness Component={MoneyInput} onValue={(v) => seen.push(v)} />);
    const input = screen.getByLabelText("Amount");
    await user.type(input, "-12.345");
    expect(input).toHaveValue("12.34");
    expect(seen.every((v) => typeof v === "string")).toBe(true);
  });

  it("refuses pasted invalid text", async () => {
    const user = userEvent.setup();
    render(<Harness Component={QuantityInput} />);
    const input = screen.getByLabelText("Amount");
    await user.click(input);
    await user.paste("1e5");
    expect(input).toHaveValue("");
    await user.paste("2.5");
    expect(input).toHaveValue("2.5");
  });

  it("quantity allows 3 decimals and 9 whole digits, not more", async () => {
    const user = userEvent.setup();
    render(<Harness Component={QuantityInput} />);
    const input = screen.getByLabelText("Amount");
    await user.type(input, "1234567890.12345");
    expect(input).toHaveValue("123456789.123");
  });

  it("percent allows 3 whole digits and 2 decimals and shows a % suffix", async () => {
    const user = userEvent.setup();
    render(<Harness Component={PercentInput} />);
    const input = screen.getByLabelText("Amount");
    await user.type(input, "12345.678");
    expect(input).toHaveValue("123.67");
    expect(screen.getByText("%")).toBeInTheDocument();
  });

  it("shows the server's message after leaving the field", async () => {
    const user = userEvent.setup();
    render(<Harness Component={PercentInput} />);
    const input = screen.getByLabelText("Amount");
    await user.type(input, "5.");
    await user.tab();
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter a percent like 12.50");
    expect(input).toHaveAttribute("aria-invalid", "true");
  });

  it("an error from the form wins and is linked to the field", () => {
    render(<MoneyInput label="Cost" value="1" onChange={() => undefined} error="Required" />);
    expect(screen.getByLabelText("Cost")).toHaveAccessibleDescription("Required");
  });
});
