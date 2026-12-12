import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fetchSchema, generateTypes } from "./openapi.mjs";

const url = process.env.OPENAPI_URL ?? "http://api:8000/openapi.json";
const target = path.resolve(import.meta.dirname, "../src/api/schema.d.ts");

const schema = await fetchSchema(url);
const output = await generateTypes(schema);
await mkdir(path.dirname(target), { recursive: true });
await writeFile(target, output, "utf8");
console.log(`Wrote ${path.relative(process.cwd(), target)} from ${url}`);
