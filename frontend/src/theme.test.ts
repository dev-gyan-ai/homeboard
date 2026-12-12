/// <reference types="node" />
import { readFileSync } from "node:fs";
import path from "node:path";

const css = readFileSync(path.join(import.meta.dirname, "styles/globals.css"), "utf8");

describe("theme (AC6)", () => {
  it("derives --primary from the --brand variable", () => {
    expect(css).toMatch(/--brand:\s*oklch/);
    expect(css).toMatch(/--primary:\s*var\(--brand\)/);
    expect(css).toMatch(/--primary-foreground:\s*var\(--brand-foreground\)/);
    expect(css).toMatch(/--color-primary:\s*var\(--primary\)/);
  });
});
