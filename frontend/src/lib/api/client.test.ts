import { afterEach, describe, expect, it, vi } from "vitest";
import {
  createApiClient,
  retryAfterSeconds,
  type Operation,
  type RequestOptions,
} from "./client";
import {
  article,
  category,
  tag,
  publisher,
  story,
  pageMeta,
} from "./fixtures.test-support";
import { matchesContract } from "./contract";
import fs from "node:fs";
import path from "node:path";

const health = {
  data: {
    service: "naijanews",
    status: "ok",
    time: "2026-11-14T12:00:00Z",
    version: "1",
  },
  meta: {},
};
const replies = {
  health,
  readiness: {
    data: {
      status: "ok",
      checks: {
        database: { status: "ok", latency_ms: 1 },
        redis: { status: "ok", latency_ms: 1 },
      },
    },
    meta: {},
  },
  articles: {
    data: [article],
    meta: { ...pageMeta, updates_version: "baseline" },
  },
  article: { data: article, meta: {} },
  categories: { data: [category], meta: pageMeta },
  tags: { data: [tag], meta: pageMeta },
  tag: { data: tag, meta: {} },
  publishers: { data: [publisher], meta: pageMeta },
  publisher: { data: publisher, meta: {} },
  stories: { data: [story], meta: pageMeta },
  story: { data: { ...story, articles: [article] }, meta: pageMeta },
  search: { data: [article], meta: pageMeta },
  updates: { data: { new_count: 3, version: "new" }, meta: {} },
};
function response(body: unknown, status = 200, headers = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}
function setup(reply: Response | (() => Promise<Response>)) {
  const fetchMock = vi.fn<typeof fetch>(
    typeof reply === "function" ? reply : async () => reply,
  );
  return {
    fetchMock,
    client: createApiClient({
      baseUrl: "https://api.example",
      fetch: fetchMock,
    }),
  };
}
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
});

describe("typed public operations", () => {
  it.each(Object.keys(replies) as Operation[])(
    "validates %s and preserves its envelope",
    async (operation) => {
      const { client, fetchMock } = setup(response(replies[operation]));
      const options =
        operation === "article" || operation === "story"
          ? { path: { id: 4 } }
          : operation === "publisher" || operation === "tag"
            ? { path: { slug: "oyo" } }
            : operation === "search"
              ? { query: { q: "Oyo" } }
              : operation === "updates"
                ? { query: { since: "initial" } }
                : {};
      const result = await client.request(
        operation,
        options as RequestOptions<typeof operation>,
      );
      expect(result.body).toEqual(replies[operation]);
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(fetchMock.mock.calls[0][1]).toMatchObject({
        method: "GET",
        credentials: "omit",
        cache: "no-store",
        redirect: "error",
      });
      expect(fetchMock.mock.calls[0][1]?.headers).not.toHaveProperty(
        "If-None-Match",
      );
    },
  );
  it("encodes literal query punctuation without introducing extra parameters", async () => {
    const { client, fetchMock } = setup(response(replies.search));
    await client.request("search", {
      query: {
        q: '"Oyo & Lagos" -sport',
        category: "politics",
        cursor: "a+b/=c",
      },
    });
    const url = new URL(String(fetchMock.mock.calls[0][0]));
    expect(url.searchParams.get("q")).toBe('"Oyo & Lagos" -sport');
    expect(url.searchParams.get("cursor")).toBe("a+b/=c");
    expect([...url.searchParams.keys()]).toEqual(["category", "cursor", "q"]);
  });
  it("uses public same-origin paths without leaking server configuration", async () => {
    vi.stubEnv("API_INTERNAL_URL", "http://private-service:5000");
    vi.stubEnv("REVALIDATION_SECRET", "private-secret");
    vi.stubEnv("NEXT_PUBLIC_API_URL", "");
    const fetchMock = vi.fn<typeof fetch>(async () => response(health));
    await createApiClient({ fetch: fetchMock }).request("health", {});
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/health");
    const clientSource = fs.readFileSync(
      path.resolve("src/lib/api/client.ts"),
      "utf8",
    );
    expect(clientSource).not.toMatch(
      /API_INTERNAL_URL|REVALIDATION_SECRET|server-only/,
    );
    expect(
      fs.readFileSync(path.resolve("src/lib/api/server.ts"), "utf8"),
    ).toContain('import "server-only"');
  });
  it.each([
    "file:///tmp/data",
    "https://user:pass@example.com",
    "https://example.com/path",
    "https://example.com/?q=secret",
  ])("rejects unsafe base %s", (baseUrl) => {
    expect(() => createApiClient({ baseUrl })).toThrow();
  });
  it.each([
    ["article", { path: { id: 9007199254740992 } }],
    ["article", { path: { id: 0 } }],
    ["tag", { path: { slug: "../internal" } }],
    ["publisher", { path: { slug: "punch\n" } }],
    ["articles", { query: { url: "http://private" } }],
    ["unknown", {}],
  ])(
    "rejects invalid path/query %s before fetch",
    async (operation, options) => {
      const { client, fetchMock } = setup(response(health));
      await expect(
        client.request(operation as Operation, options as never),
      ).rejects.toMatchObject({ kind: "input" });
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );
  it("accepts documented query keys for every public operation", async () => {
    const spec = JSON.parse(
      fs.readFileSync(path.resolve("../docs/openapi/v1.json"), "utf8"),
    );
    const routes = {
      health: "/health",
      readiness: "/health/ready",
      articles: "/articles",
      article: "/articles/{id}",
      categories: "/categories",
      tags: "/tags",
      tag: "/tags/{slug}",
      publishers: "/publishers",
      publisher: "/publishers/{slug}",
      stories: "/stories",
      story: "/stories/{id}",
      search: "/search",
      updates: "/updates",
    } as const;
    for (const operation of Object.keys(routes) as Operation[]) {
      const parameters: { name: string; in: string }[] =
        spec.paths[`/api/v1${routes[operation]}`].get.parameters ?? [];
      const query = Object.fromEntries(
        parameters
          .filter((p) => p.in === "query")
          .map((p) => [p.name, p.name === "limit" ? 20 : "literal"]),
      );
      const options = {
        query,
        path: routes[operation].includes("{id}")
          ? { id: 4 }
          : routes[operation].includes("{slug}")
            ? { slug: "oyo" }
            : undefined,
      };
      const { client, fetchMock } = setup(response(replies[operation]));
      await client.request(
        operation,
        options as RequestOptions<typeof operation>,
      );
      const url = new URL(String(fetchMock.mock.calls[0][0]));
      expect([...url.searchParams.keys()].sort()).toEqual(
        Object.keys(query).sort(),
      );
      await expect(
        client.request(operation, {
          ...options,
          query: { ...query, unexpected: "bad" },
        } as never),
      ).rejects.toMatchObject({ kind: "input" });
      expect(fetchMock).toHaveBeenCalledTimes(1);
    }
  });
});

describe("problems, protocol and failure boundaries", () => {
  it.each([
    [400, "invalid_cursor"],
    [400, "invalid_update_version"],
    [404, "not_found"],
    [422, "validation_failed"],
    [429, "rate_limited"],
    [503, "service_unavailable"],
  ])("preserves %i %s without retries", async (status, code) => {
    const body = {
      status,
      code,
      title: "Problem",
      errors: { q: ["Invalid query"] },
    };
    const { client, fetchMock } = setup(
      response(body, status, {
        "content-type": "application/problem+json",
        "retry-after": "5",
      }),
    );
    await expect(client.request("health", {})).rejects.toMatchObject({
      kind: "problem",
      status,
      problem: body,
      retryAfterSeconds: 5,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
  it.each([
    new Response("<html>proxy</html>", { status: 503 }),
    response({ status: 400, code: "wrong" }, 503, {
      "content-type": "application/problem+json",
    }),
    new Response("invalid", {
      status: 503,
      headers: { "content-type": "application/problem+json" },
    }),
  ])("handles nonconforming errors as HTTP failures", async (reply) => {
    await expect(
      setup(reply).client.request("health", {}),
    ).rejects.toMatchObject({ kind: "http", status: 503 });
  });
  it("never reads a bodyless 304 or invents an earlier representation", async () => {
    const reply = new Response(null, { status: 304 });
    const json = vi.spyOn(reply, "json");
    await expect(
      setup(reply).client.request("health", {}),
    ).rejects.toMatchObject({ kind: "contract", status: 304 });
    expect(json).not.toHaveBeenCalled();
  });
  it.each([
    response({ data: [], meta: {} }),
    response(health, 200, { "content-type": "text/html" }),
    new Response("{", { headers: { "content-type": "application/json" } }),
  ])("rejects malformed successful responses", async (reply) => {
    await expect(
      setup(reply).client.request("health", {}),
    ).rejects.toMatchObject({ kind: "contract" });
  });
  it.each([
    { ...article, id: 9007199254740992 },
    { ...article, story_id: 0 },
    { ...article, url: "javascript:alert(1)" },
    { ...article, image: { url: "https://publisher/image.jpg" } },
    { ...article, categories: [{ ...category, id: -1 }] },
    { ...article, published_at: "yesterday" },
  ])("rejects unsafe article contract values", async (badArticle) => {
    await expect(
      setup(response({ data: badArticle, meta: {} })).client.request(
        "article",
        { path: { id: 4 } },
      ),
    ).rejects.toMatchObject({ kind: "contract" });
  });
  it("rejects a continuation flag without its cursor", () => {
    expect(
      matchesContract("SearchList", {
        data: [],
        meta: { has_more: true, next_cursor: null },
      }),
    ).toBe(false);
  });
  it("classifies network failure without exposing transport exception details", async () => {
    const { client } = setup(async () => {
      throw new Error("internal origin and credentials");
    });
    await expect(client.request("health", {})).rejects.toMatchObject({
      kind: "network",
      message: "News API network",
    });
  });
  it("times out a pending request at five seconds", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(
      (_url: string | URL | Request, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) =>
          init?.signal?.addEventListener("abort", () =>
            reject(new Error("aborted")),
          ),
        ),
    );
    const request = createApiClient({ fetch: fetchMock }).request("health", {});
    const assertion = expect(request).rejects.toMatchObject({
      kind: "timeout",
    });
    await vi.advanceTimersByTimeAsync(5000);
    await assertion;
    expect(vi.getTimerCount()).toBe(0);
  });
  it("supports cancellation and already-aborted callers", async () => {
    const controller = new AbortController();
    const fetchMock = vi.fn(
      (_url: string | URL | Request, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) =>
          init?.signal?.addEventListener("abort", () =>
            reject(new Error("cancelled")),
          ),
        ),
    );
    const client = createApiClient({ fetch: fetchMock });
    const request = client.request("health", { signal: controller.signal });
    controller.abort();
    await expect(request).rejects.toMatchObject({ kind: "aborted" });
    await expect(
      client.request("health", { signal: controller.signal }),
    ).rejects.toMatchObject({ kind: "aborted" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
  it("parses Retry-After delta/date and rejects malformed values", () => {
    expect(retryAfterSeconds("5")).toBe(5);
    expect(
      retryAfterSeconds(
        "Sat, 14 Nov 2026 12:00:05 GMT",
        Date.parse(article.published_at),
      ),
    ).toBe(5);
    expect(retryAfterSeconds("-1")).toBeUndefined();
    expect(retryAfterSeconds("1.5")).toBeUndefined();
  });
});
