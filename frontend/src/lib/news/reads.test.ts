// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
import {
  readCategory,
  readFeed,
  readPublisher,
  readStory,
  readTag,
  attempt,
} from "./reads";
import { ApiError } from "@/lib/api/client";
import {
  fixtureApi,
  jsonResponse,
  problem,
  category,
  coverage,
  pageMeta,
  story,
} from "./fixtures.test-support";

beforeEach(() => {
  vi.stubEnv("API_INTERNAL_URL", "http://fixture.test");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
describe("bounded public reads", () => {
  it("finds a category on a later page without treating the first page as exhaustive", async () => {
    const fetch = fixtureApi((url) =>
      url.pathname === "/api/v1/categories"
        ? jsonResponse({
            data: url.searchParams.has("cursor") ? [category] : [],
            meta: url.searchParams.has("cursor")
              ? pageMeta
              : { has_more: true, next_cursor: "page2" },
          })
        : undefined,
    );
    vi.stubGlobal("fetch", fetch);
    expect(await readCategory("politics")).toEqual({
      ok: true,
      value: category,
    });
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(String(fetch.mock.calls[1][0])).toContain("cursor=page2&limit=100");
  });
  it("only reports absence after complete discovery exhaustion", async () => {
    vi.stubGlobal("fetch", fixtureApi());
    expect(await readCategory("absent")).toEqual({ ok: true, value: null });
  });
  it("stops repeated discovery cursors as an unavailable lookup", async () => {
    const fetch = fixtureApi(() =>
      jsonResponse({
        data: [],
        meta: { has_more: true, next_cursor: "repeated" },
      }),
    );
    vi.stubGlobal("fetch", fetch);
    expect(await readCategory("absent")).toMatchObject({
      ok: false,
      error: { kind: "contract" },
    });
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it("caps discovery at ten pages and never calls a capped lookup missing", async () => {
    let pages = 0;
    const fetch = fixtureApi(() =>
      jsonResponse({
        data: [],
        meta: { has_more: true, next_cursor: `page${++pages}` },
      }),
    );
    vi.stubGlobal("fetch", fetch);
    expect(await readCategory("absent")).toMatchObject({
      ok: false,
      error: { kind: "contract" },
    });
    expect(fetch).toHaveBeenCalledTimes(10);
  });
  it.each([400, 404, 429, 503])(
    "does not turn discovery %i into missing category",
    async (status) => {
      vi.stubGlobal(
        "fetch",
        fixtureApi(() =>
          problem(status, status === 404 ? "not_found" : "service_unavailable"),
        ),
      );
      expect(await readCategory("absent")).toMatchObject({
        ok: false,
        error: { status },
      });
    },
  );
  it("preserves independent section results and identical category/tag filter inputs", async () => {
    const fetch = fixtureApi((url) =>
      url.pathname === "/api/v1/stories"
        ? problem(503, "service_unavailable")
        : undefined,
    );
    vi.stubGlobal("fetch", fetch);
    const feed = await readFeed("politics", "oyo", "article-page2");
    expect(feed.stories).toMatchObject({ ok: false, error: { status: 503 } });
    expect(feed.articles.ok).toBe(true);
    const urls = fetch.mock.calls.map(([url]) => new URL(String(url)));
    for (const path of ["stories", "articles"]) {
      const url = urls.find((url) => url.pathname.endsWith(`/${path}`))!;
      expect(url.searchParams.get("category")).toBe("politics");
      expect(url.searchParams.get("tag")).toBe("oyo");
      expect(url.searchParams.get("limit")).toBe(
        path === "stories" ? "10" : "20",
      );
      expect(url.searchParams.get("cursor")).toBe(
        path === "articles" ? "article-page2" : null,
      );
    }
    expect(fetch).toHaveBeenCalledTimes(3);
  });
  it("uses direct tag/publisher resources and treats explicit public 404 as missing", async () => {
    const fetch = fixtureApi();
    vi.stubGlobal("fetch", fetch);
    expect(await readTag("inactive")).toEqual({ ok: true, value: null });
    expect(await readPublisher("inactive")).toEqual({ ok: true, value: null });
    expect(
      fetch.mock.calls.map(([url]) => new URL(String(url)).pathname),
    ).toEqual(["/api/v1/tags/inactive", "/api/v1/publishers/inactive"]);
  });
  it("does not mistake a proxy 404 for a missing resource", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi(() => new Response("Proxy not found", { status: 404 })),
    );
    expect(await readPublisher("punch")).toMatchObject({
      ok: false,
      error: { kind: "http", status: 404 },
    });
  });
  it("reads every member of a 45-report story through story-bound continuation requests", async () => {
    const fetch = fixtureApi();
    vi.stubGlobal("fetch", fetch);
    const pages = await Promise.all([
      readStory(5),
      readStory(5, "story5-page2"),
      readStory(5, "story5-page3"),
    ]);
    const articles = pages.flatMap((page) =>
      page.ok ? page.value.data.articles : [],
    );
    expect(articles.map((row) => row.id)).toEqual(
      coverage.map((row) => row.id),
    );
    expect(new Set(articles.map((row) => row.id)).size).toBe(45);
    expect(pages[2]).toMatchObject({
      ok: true,
      value: { meta: pageMeta, data: { publisher_count: 4 } },
    });
    expect(
      fetch.mock.calls.every(
        ([url]) => new URL(String(url)).pathname === "/api/v1/stories/5",
      ),
    ).toBe(true);
  });
  it("rejects mismatched story identity or unrelated members", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi(() =>
        jsonResponse({
          data: { ...story, articles: [{ ...coverage[0], story_id: 6 }] },
          meta: pageMeta,
        }),
      ),
    );
    expect(await readStory(5)).toMatchObject({
      ok: false,
      error: { kind: "contract" },
    });
  });
  it("does not swallow programming errors or request unknown endpoints", async () => {
    await expect(
      attempt(async () => {
        throw new Error("Programming error");
      }),
    ).rejects.toThrow("Programming error");
    expect(
      await attempt(async () => {
        throw new ApiError("timeout");
      }),
    ).toMatchObject({ ok: false, error: { kind: "timeout" } });
  });
});
