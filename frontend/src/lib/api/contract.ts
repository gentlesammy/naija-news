import schemas from "./response-contract.json";
import { matchesResponseContract } from "./response-validator";
export { isHttpUrl } from "./response-validator";

export function matchesContract(
  name: keyof typeof schemas,
  value: unknown,
): boolean {
  return (
    matchesResponseContract(schemas, name, value) && safePublicValues(value)
  );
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
