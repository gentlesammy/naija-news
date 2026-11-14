import { vi } from "vitest";
import {
  article,
  category,
  publisher,
  story,
  tag,
  pageMeta,
} from "@/lib/api/fixtures.test-support";

export { article, category, publisher, story, tag, pageMeta };
export function jsonResponse(
  body: unknown,
  status = 200,
  headers: Record<string, string> = {},
) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}
export function problem(status: number, code: string) {
  return jsonResponse({ status, code, title: "Fixture problem" }, status, {
    "content-type": "application/problem+json",
    "retry-after": "5",
  });
}
export const coverage = Array.from({ length: 45 }, (_, index) => ({
  ...article,
  id: 100 + index,
  title: `Coverage report ${index + 1}`,
  story_id: story.id,
  published_at: new Date(
    Date.parse(article.published_at) - index * 60000,
  ).toISOString(),
}));
export function fixtureApi(override?: (url: URL) => Response | undefined) {
  return vi.fn<typeof fetch>(async (input) => {
    const url = new URL(String(input));
    const custom = override?.(url);
    if (custom) return custom;
    switch (url.pathname) {
      case "/api/v1/categories":
        return jsonResponse({ data: [category], meta: pageMeta });
      case "/api/v1/tags/oyo":
        return jsonResponse({ data: tag, meta: {} });
      case "/api/v1/publishers/punch":
        return jsonResponse({ data: publisher, meta: {} });
      case "/api/v1/stories":
        return jsonResponse({ data: [story], meta: pageMeta });
      case "/api/v1/articles":
        return jsonResponse({
          data: [article],
          meta: { ...pageMeta, updates_version: "baseline" },
        });
      case "/api/v1/stories/5": {
        const cursor = url.searchParams.get("cursor");
        if (cursor && !["story5-page2", "story5-page3"].includes(cursor))
          return problem(400, "invalid_cursor");
        const start =
          cursor === "story5-page2" ? 20 : cursor === "story5-page3" ? 40 : 0;
        return jsonResponse({
          data: { ...story, articles: coverage.slice(start, start + 20) },
          meta: {
            has_more: start < 40,
            next_cursor:
              start < 40 ? `story5-page${start === 0 ? 2 : 3}` : null,
          },
        });
      }
      default:
        return problem(404, "not_found");
    }
  });
}
