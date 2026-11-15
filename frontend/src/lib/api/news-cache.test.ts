// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
const state = vi.hoisted(() => ({
  entries: new Map<string, { value: unknown; tags: string[] }>(),
  policies: [] as { tags: string[]; revalidate: number }[],
}));
vi.mock("next/cache", () => ({
  unstable_cache:
    (
      read: () => Promise<unknown>,
      keys: string[],
      policy: { tags: string[]; revalidate: number },
    ) =>
    async () => {
      state.policies.push(policy);
      const key = JSON.stringify(keys);
      const cached = state.entries.get(key);
      if (cached) return structuredClone(cached.value);
      const value = await read(); // Throws are never stored, like Next's adapter.
      state.entries.set(key, {
        value: structuredClone(value),
        tags: policy.tags,
      });
      return value;
    },
  revalidateTag: (tag: string) => {
    for (const [key, value] of state.entries)
      if (value.tags.includes(tag)) state.entries.delete(key);
  },
}));
import { revalidateTag } from "next/cache";
import { cachedNews, newsTags } from "./news-cache";
import {
  fixtureApi,
  article,
  story,
  coverage,
  pageMeta,
  jsonResponse,
  problem,
} from "@/lib/news/fixtures.test-support";

const now = Date.parse("2026-11-14T12:00:00Z");
function fresh(body: unknown, seconds = 60, age = 0) {
  const stamp = Date.now();
  return jsonResponse(body, 200, {
    "cache-control": `public, max-age=${seconds}, must-revalidate`,
    age: String(age),
    date: new Date(stamp).toUTCString(),
    expires: new Date(stamp + seconds * 1000).toUTCString(),
  });
}
const articles = (title: string) => ({
  data: [{ ...article, title }],
  meta: { ...pageMeta, updates_version: "baseline" },
});
beforeEach(() => {
  state.entries.clear();
  state.policies.length = 0;
  vi.useFakeTimers();
  vi.setSystemTime(now);
  vi.stubEnv("API_INTERNAL_URL", "http://fixture.test");
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("guarded tagged news envelopes", () => {
  it("caches only admitted first-page variants with original deadlines and no-store origin fetches", async () => {
    const fetch = fixtureApi(() => fresh(articles("first"), 60, 10));
    vi.stubGlobal("fetch", fetch);
    const first = await cachedNews("articles", {
      query: { limit: 20, category: "politics" },
    });
    vi.setSystemTime(now + 10000);
    const second = await cachedNews("articles", {
      query: { category: "politics", limit: 20 },
    });
    expect(second).toEqual(first);
    expect(fetch).toHaveBeenCalledOnce();
    expect(fetch.mock.calls[0][1]).toMatchObject({
      cache: "no-store",
      credentials: "omit",
    });
    expect(state.policies[0]).toEqual({
      tags: ["articles", "category:politics"],
      revalidate: 60,
    });
  });
  it("selectively invalidates matching scopes and broad articles invalidates all news", async () => {
    let title = "before";
    const fetch = fixtureApi(() => fresh(articles(title)));
    vi.stubGlobal("fetch", fetch);
    const a = { query: { category: "politics", limit: 20 } };
    const b = { query: { tag: "oyo", limit: 20 } };
    await cachedNews("articles", a);
    await cachedNews("articles", b);
    title = "after";
    revalidateTag("category:politics", { expire: 0 });
    expect((await cachedNews("articles", a)).body.data[0].title).toBe("after");
    expect((await cachedNews("articles", b)).body.data[0].title).toBe("before");
    expect(fetch).toHaveBeenCalledTimes(3);
    revalidateTag("articles", { expire: 0 });
    expect((await cachedNews("articles", b)).body.data[0].title).toBe("after");
  });
  it("never renders stale framework data after the original deadline, even on origin failure", async () => {
    let unavailable = false;
    const fetch = fixtureApi(() =>
      unavailable
        ? problem(503, "service_unavailable")
        : fresh(articles("old")),
    );
    vi.stubGlobal("fetch", fetch);
    await cachedNews("articles", { query: { limit: 20 } });
    unavailable = true;
    vi.setSystemTime(now + 59000);
    await expect(
      cachedNews("articles", { query: { limit: 20 } }),
    ).rejects.toMatchObject({ status: 503 });
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it("rejects cached entries after a backwards clock jump", async () => {
    const fetch = fixtureApi(() => fresh(articles("current")));
    vi.stubGlobal("fetch", fetch);
    await cachedNews("articles", {});
    vi.setSystemTime(now - 1000);
    await cachedNews("articles", {});
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it("uses five-second story deadlines, including detail coverage", async () => {
    const fetch = fixtureApi((url) =>
      fresh(
        url.pathname.endsWith("/5")
          ? {
              data: { ...story, articles: coverage.slice(0, 20) },
              meta: pageMeta,
            }
          : { data: [story], meta: pageMeta },
        5,
      ),
    );
    vi.stubGlobal("fetch", fetch);
    await cachedNews("stories", { query: { limit: 10, tag: "oyo" } });
    await cachedNews("story", { path: { id: 5 }, query: { limit: 20 } });
    expect(state.policies.map((p) => p.tags)).toEqual([
      ["articles", "tag:oyo"],
      ["articles", "story:5"],
    ]);
    expect(state.policies.every((p) => p.revalidate === 5)).toBe(true);
    vi.setSystemTime(now + 4000);
    await cachedNews("story", { path: { id: 5 }, query: { limit: 20 } });
    expect(fetch).toHaveBeenCalledTimes(3);
  });
  it("bypasses every continuation and cancellable/since read", async () => {
    vi.stubGlobal("fetch", fixtureApi());
    await cachedNews("articles", { query: { cursor: "page2" } });
    await cachedNews("stories", { query: { cursor: "page2" } });
    await cachedNews("story", {
      path: { id: 5 },
      query: { cursor: "story5-page2" },
    });
    await cachedNews("articles", { query: { since: "2026-11-14T00:00:00Z" } });
    await cachedNews("articles", { signal: new AbortController().signal });
    expect(state.policies).toHaveLength(0);
    expect(state.entries.size).toBe(0);
  });
  it.each(["no-store", "missing", "expired", "uncertain"])(
    "does not store %s responses or double-fetch uncacheable misses",
    async (mode) => {
      const fetch = fixtureApi(() =>
        mode === "no-store"
          ? jsonResponse(articles("current"), 200, {
              "cache-control": "no-store",
            })
          : mode === "missing"
            ? jsonResponse(articles("current"))
            : mode === "expired"
              ? fresh(articles("current"), 60, 60)
              : fresh(articles("current"), 60, -1),
      );
      vi.stubGlobal("fetch", fetch);
      await cachedNews("articles", {});
      await cachedNews("articles", {});
      expect(fetch).toHaveBeenCalledTimes(2);
      expect(state.entries.size).toBe(0);
    },
  );
  it("does not cache errors, invalid responses or wrong story identity", async () => {
    const fetch = fixtureApi(() => problem(429, "rate_limited"));
    vi.stubGlobal("fetch", fetch);
    await expect(cachedNews("articles", {})).rejects.toMatchObject({
      status: 429,
    });
    vi.stubGlobal(
      "fetch",
      fixtureApi(() =>
        fresh({ data: { ...story, id: 6, articles: [] }, meta: pageMeta }, 5),
      ),
    );
    await expect(
      cachedNews("story", { path: { id: 5 } }),
    ).rejects.toMatchObject({ kind: "contract" });
    expect(state.entries.size).toBe(0);
  });
  it("binds cache keys to origin, operation, page size and every filter", async () => {
    const fetch = fixtureApi(() => fresh(articles("variant")));
    vi.stubGlobal("fetch", fetch);
    await cachedNews("articles", { query: { limit: 20 } });
    await cachedNews("articles", { query: { limit: 10 } });
    await cachedNews("articles", { query: { limit: 20, publisher: "punch" } });
    vi.stubEnv("API_INTERNAL_URL", "http://other.fixture");
    await cachedNews("articles", { query: { limit: 20 } });
    expect(fetch).toHaveBeenCalledTimes(4);
    expect(newsTags("articles", { query: { publisher: "punch" } })).toEqual([
      "articles",
      "publisher:punch",
    ]);
    expect(() =>
      newsTags("articles", { query: { category: "bad\n" } }),
    ).toThrow();
  });
});
