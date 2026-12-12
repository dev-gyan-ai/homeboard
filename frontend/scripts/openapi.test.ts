import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { generateTypes, isFresh } from "./openapi.mjs";

type Schema = Record<string, unknown> & {
  components: { schemas: { HealthResponse: { properties: Record<string, unknown> } } };
};

const sample = JSON.parse(
  readFileSync(path.join(import.meta.dirname, "__fixtures__/openapi.sample.json"), "utf8"),
) as Schema;

describe("API client drift check (AC4)", () => {
  it("generates types containing the health path", async () => {
    const out = await generateTypes(sample);
    expect(out).toContain('"/api/health"');
    expect(out).toContain("Do not edit it by hand");
  });

  it("is fresh when the schema is unchanged", async () => {
    const committed = await generateTypes(sample);
    expect(isFresh(await generateTypes(sample), committed)).toBe(true);
  });

  it("is stale when the backend schema gains a property without regeneration", async () => {
    const committed = await generateTypes(sample);
    const changed = structuredClone(sample);
    changed.components.schemas.HealthResponse.properties["extra"] = { type: "string" };
    expect(isFresh(await generateTypes(changed), committed)).toBe(false);
  });
});
