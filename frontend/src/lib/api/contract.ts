import schemas from "./response-contract.json";

// Runtime validation is derived from OpenAPI; API types remain generated schema.d.ts.
type Rule = {
  $ref?: string;
  type?: string;
  nullable?: boolean;
  required?: string[];
  additionalProperties?: boolean | Record<string, unknown>;
  properties?: Record<string, Rule>;
  items?: Rule;
  enum?: unknown[];
  format?: string;
  minimum?: number;
  maximum?: number;
  minLength?: number;
  maxLength?: number;
  minItems?: number;
  maxItems?: number;
  pattern?: string;
};
const rules: Record<string, Rule> = schemas;

export function matchesContract(
  name: keyof typeof schemas,
  value: unknown,
): boolean {
  function matches(rule: Rule, item: unknown): boolean {
    if (rule.$ref) return matches(rules[rule.$ref.split("/").at(-1)!], item);
    if (item === null) return rule.nullable === true;
    if (rule.enum && !rule.enum.includes(item)) return false;
    switch (rule.type) {
      case "object": {
        if (typeof item !== "object" || Array.isArray(item)) return false;
        const record = item as Record<string, unknown>;
        if (rule.required?.some((key) => !(key in record))) return false;
        if (
          rule.additionalProperties === false &&
          Object.keys(record).some(
            (key) => !Object.hasOwn(rule.properties ?? {}, key),
          )
        )
          return false;
        return Object.entries(rule.properties ?? {}).every(
          ([key, child]) => !(key in record) || matches(child, record[key]),
        );
      }
      case "array":
        return (
          Array.isArray(item) &&
          item.length >= (rule.minItems ?? 0) &&
          item.length <= (rule.maxItems ?? Infinity) &&
          item.every((child) => !rule.items || matches(rule.items, child))
        );
      case "integer":
      case "number":
        return (
          typeof item === "number" &&
          Number.isFinite(item) &&
          (rule.type !== "integer" || Number.isSafeInteger(item)) &&
          item >= (rule.minimum ?? -Infinity) &&
          item <= (rule.maximum ?? Infinity)
        );
      case "boolean":
        return typeof item === "boolean";
      case "string":
        if (
          typeof item !== "string" ||
          Array.from(item).length < (rule.minLength ?? 0) ||
          Array.from(item).length > (rule.maxLength ?? Infinity)
        )
          return false;
        // Python's end-of-string anchor is not a JavaScript regexp escape.
        if (
          rule.pattern &&
          !new RegExp(rule.pattern.replace(/\\Z/g, "$(?![\\s\\S])")).test(item)
        )
          return false;
        if (
          rule.format === "date-time" &&
          (!/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/.test(item) ||
            !Number.isFinite(Date.parse(item)))
        )
          return false;
        if (rule.format === "url" && !isHttpUrl(item)) return false;
        return true;
      default:
        return true;
    }
  }
  return matches(rules[name], value) && safePublicValues(value);
}

export function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return (
      ["https:", "http:"].includes(url.protocol) &&
      !url.username &&
      !url.password
    );
  } catch {
    return false;
  }
}

function safePublicValues(value: unknown): boolean {
  if (!value || typeof value !== "object") return true;
  if (Array.isArray(value)) return value.every(safePublicValues);
  const record = value as Record<string, unknown>;
  for (const key of ["id", "story_id", "publisher_count"]) {
    if (
      key in record &&
      (typeof record[key] !== "number" ||
        !Number.isSafeInteger(record[key]) ||
        record[key] < 1)
    )
      return false;
  }
  if ("image" in record && record.image !== null) return false;
  if (
    "has_more" in record &&
    (record.has_more
      ? typeof record.next_cursor !== "string" || !record.next_cursor
      : record.next_cursor !== null)
  )
    return false;
  return Object.values(record).every(safePublicValues);
}
