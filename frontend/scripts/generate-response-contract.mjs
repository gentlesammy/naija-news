import { readFile, writeFile } from "node:fs/promises";
import { format } from "prettier";

const source = JSON.parse(
  await readFile(
    new URL("../../docs/openapi/v1.json", import.meta.url),
    "utf8",
  ),
);
const schemas = {};
function collect(value) {
  if (!value || typeof value !== "object") return;
  if (
    [
      "allOf",
      "anyOf",
      "oneOf",
      "not",
      "if",
      "then",
      "else",
      "contains",
      "patternProperties",
    ].some((key) => key in value)
  ) {
    throw new Error(
      "Unsupported response schema composition; extend the runtime validator first",
    );
  }
  if (
    typeof value.type === "string" &&
    !["object", "array", "integer", "number", "boolean", "string"].includes(
      value.type,
    )
  ) {
    throw new Error("Unsupported response schema type");
  }
  if (value.$ref) {
    const name = value.$ref.split("/").at(-1);
    if (!(name in schemas)) {
      schemas[name] = source.components.schemas[name];
      collect(schemas[name]);
    }
  }
  for (const child of Object.values(value)) collect(child);
}
for (const path of Object.values(source.paths)) {
  collect(path.get?.responses?.["200"]?.content?.["application/json"]?.schema);
}
collect({ $ref: "#/components/schemas/Problem" });
const output =
  JSON.stringify(
    Object.fromEntries(
      Object.entries(schemas).sort(([a], [b]) => a.localeCompare(b)),
    ),
    null,
    2,
  ) + "\n";
const formatted = await format(output, { parser: "json" });
const target = new URL(
  "../src/lib/api/response-contract.json",
  import.meta.url,
);
if (process.argv.includes("--check")) {
  if ((await readFile(target, "utf8")).replace(/\r\n/g, "\n") !== formatted) {
    throw new Error("Response contract is stale; run pnpm types");
  }
} else {
  await writeFile(target, formatted);
}
