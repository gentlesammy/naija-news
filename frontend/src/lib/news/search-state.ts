import type { RequestOptions } from "@/lib/api/client";
import { pageQuery, validSlug, type SearchParams } from "./route-state";

export type SearchValues = Pick<
  NonNullable<RequestOptions<"search">["query"]>,
  "q" | "category" | "publisher" | "cursor"
>;
// Match Python's Unicode whitespace policy for input bounds only. Never fold,
// rewrite a submitted query, parse web-search syntax or reproduce SQL identity.
const whitespace =
  "\\u0009-\\u000d\\u001c-\\u0020\\u0085\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
export function validQueryText(value: string): boolean {
  const text = value.normalize("NFC");
  if (
    Array.from(text).some(
      (char) =>
        /[\p{Cc}\p{Cs}]/u.test(char) && !["\t", "\r", "\n"].includes(char),
    )
  )
    return false;
  const trimmed = text.replace(
    new RegExp(`^[${whitespace}]+|[${whitespace}]+$`, "gu"),
    "",
  );
  return Array.from(trimmed).length >= 2 && Array.from(trimmed).length <= 200;
}
export function searchQuery(params: SearchParams): {
  values: SearchValues;
  issue?: string;
  idle: boolean;
} {
  const values: SearchValues = {
    q: typeof params.q === "string" ? params.q : "",
  };
  for (const key of ["category", "publisher"] as const)
    if (typeof params[key] === "string" && params[key])
      values[key] = params[key];
  if (typeof params.cursor === "string") values.cursor = params.cursor;
  let issue: string | undefined;
  if (
    Object.entries(params).some(
      ([key, value]) =>
        !["q", "category", "publisher", "cursor"].includes(key) ||
        Array.isArray(value),
    )
  )
    issue =
      "Use each search parameter once. Only query, category, publisher and cursor are supported.";
  else if (
    [values.category, values.publisher].some(
      (value) => value !== undefined && !validSlug(value),
    )
  )
    issue = "Choose a valid category and publisher short name.";
  else if (params.q === undefined && params.cursor !== undefined)
    issue = "Enter a query before using a result-page link.";
  else if (params.q !== undefined && !validQueryText(values.q))
    issue = "Enter 2 to 200 characters, without invalid control characters.";
  else if (
    !pageQuery(params.cursor === undefined ? {} : { cursor: params.cursor }).ok
  )
    issue = "This result-page link is invalid. Start the search again.";
  return { values, issue, idle: params.q === undefined && !issue };
}
export function searchHref(values: SearchValues, cursor?: string): string {
  const query = new URLSearchParams({ q: values.q });
  if (values.category) query.set("category", values.category);
  if (values.publisher) query.set("publisher", values.publisher);
  if (cursor) query.set("cursor", cursor);
  return `/search?${query}`;
}
