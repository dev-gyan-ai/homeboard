import { readFile } from "node:fs/promises";
import path from "node:path";
import { fetchSchema, generateTypes, isFresh } from "./openapi.mjs";

const url = process.env.OPENAPI_URL ?? "http://api:8000/openapi.json";
const target = path.resolve(import.meta.dirname, "../src/api/schema.d.ts");

const generated = await generateTypes(await fetchSchema(url));
const existing = await readFile(target, "utf8").catch(() => "");

if (!isFresh(generated, existing)) {
  console.error("API client is stale: run `make gen-api` and commit");
  process.exit(1);
}
console.log("API client is up to date");
