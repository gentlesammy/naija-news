import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  articleScope,
  listHref,
  pageHref,
  appendPage,
  fetchListPage,
  uniqueRows,
  type ListScope,
} from "./pagination";
import { feedQuery, pageQuery } from "./route-state";
import { article, story, pageMeta } from "@/lib/api/fixtures.test-support";
beforeEach(() => vi.stubEnv("NEXT_PUBLIC_API_URL", "http://public.fixture"));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
describe("endpoint-bound pagination", () => {
  it("keeps both feed cursors independent and other routes strict", () => {
    expect(
      feedQuery({ cursor: "articles+/=", stories_cursor: "stories+/=" }),
    ).toEqual({ ok: true, cursor: "articles+/=", storiesCursor: "stories+/=" });
    for (const query of [
      { stories_cursor: ["a", "b"] },
      { stories_cursor: "" },
      { stories_cursor: "bad cursor" },
      { q: "unused" },
    ])
      expect(feedQuery(query)).toEqual({ ok: false });
    expect(pageQuery({ stories_cursor: "only-feeds" })).toEqual({ ok: false });
    expect(
      Object.fromEntries(
        new URL(
          pageHref(
            "/categories/politics",
            "stories_cursor",
            "next+/=",
            "article-page",
          ),
          "https://news.test",
        ).searchParams,
      ),
    ).toEqual({ cursor: "article-page", stories_cursor: "next+/=" });
  });
  it("derives existing article scopes and preserves exact search/filter bindings", () => {
    expect(articleScope("/")).toEqual({ kind: "articles", query: {} });
    expect(articleScope("/categories/politics").query).toEqual({
      category: "politics",
    });
    expect(articleScope("/tags/oyo").query).toEqual({ tag: "oyo" });
    expect(articleScope("/publishers/punch").query).toEqual({
      publisher: "punch",
    });
    const scope: ListScope = {
      kind: "search",
      query: {
        q: '"fuel subsidy" -petrol',
        category: "economy",
        publisher: "punch",
      },
    };
    expect(
      Object.fromEntries(
        new URL(listHref(scope, "/search", "signed+/="), "https://news.test")
          .searchParams,
      ),
    ).toEqual({
      q: scope.query.q,
      category: "economy",
      publisher: "punch",
      cursor: "signed+/=",
    });
    expect(listHref(scope, "/search")).not.toContain("cursor");
  });
  it("deduplicates by ID without replacing first-seen records or re-ranking", () => {
    const later = { ...article, id: 99, title: "Later API row" };
    expect(
      uniqueRows(
        [article],
        [{ ...article, title: "Duplicate replacement" }, later, later],
      ),
    ).toEqual([article, later]);
    expect(() =>
      appendPage(
        { kind: "articles", data: [article], meta: pageMeta },
        { kind: "stories", data: [story], meta: pageMeta },
      ),
    ).toThrow();
  });
  it.each(["wrong-story", "foreign-member"])(
    "rejects %s coverage responses",
    async (mode) => {
      vi.stubGlobal(
        "fetch",
        vi.fn(
          async () =>
            new Response(
              JSON.stringify({
                data: {
                  ...story,
                  id: mode === "wrong-story" ? 6 : 5,
                  articles: [
                    { ...article, story_id: mode === "foreign-member" ? 6 : 5 },
                  ],
                },
                meta: pageMeta,
              }),
              { headers: { "content-type": "application/json" } },
            ),
        ),
      );
      await expect(
        fetchListPage(
          { kind: "coverage", id: 5 },
          "opaque",
          new AbortController().signal,
        ),
      ).rejects.toMatchObject({ kind: "contract" });
    },
  );
});
