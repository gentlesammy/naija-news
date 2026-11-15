import "server-only";
import { unstable_cache } from "next/cache";
import { ApiError, type ApiResult, type RequestOptions } from "./client";
import { serverApi } from "./server";

type CachedOperation = "articles" | "stories" | "story";
const POLICY = "news-envelope-v1";

// Only bounded, first-page news variants enter the framework data cache.
export function newsTags<K extends CachedOperation>(
  operation: K,
  options: RequestOptions<K>,
): string[] | null {
  const query = options.query;
  if (query?.cursor !== undefined || "since" in (query ?? {})) return null;
  const tags = ["articles"];
  if (operation === "story") {
    const id = (options as RequestOptions<"story">).path.id;
    if (!Number.isSafeInteger(id) || id < 1) throw new ApiError("input");
    tags.push(`story:${id}`);
  } else {
    for (const kind of ["category", "tag", "publisher"] as const) {
      const value = (query as RequestOptions<"articles">["query"])?.[kind];
      if (value !== undefined) {
        if (
          !/^[a-z0-9]+(?:-[a-z0-9]+)*$(?![\s\S])/.test(value) ||
          value.length > 100
        )
          throw new ApiError("input");
        tags.push(`${kind}:${value}`);
      }
    }
  }
  return tags;
}

class Uncacheable extends Error {
  constructor(readonly result: ApiResult<CachedOperation>) {
    super("News representation is not cacheable");
  }
}

function current(result: ApiResult<CachedOperation>, now = Date.now()) {
  const { receivedAt, expiresAt } = result.freshness;
  return (
    expiresAt !== null &&
    Number.isFinite(receivedAt) &&
    Number.isFinite(expiresAt) &&
    now >= receivedAt &&
    now < expiresAt
  );
}

export async function cachedNews<K extends CachedOperation>(
  operation: K,
  options: RequestOptions<K>,
): Promise<ApiResult<K>> {
  const tags = newsTags(operation, options);
  // Continuations and cancellable reads must never outlive their traversal.
  if (!tags || options.signal) return serverApi().request(operation, options);
  const variant = JSON.stringify({
    path: options.path,
    query: Object.fromEntries(
      Object.entries(options.query ?? {})
        .filter(([, value]) => value !== undefined)
        .sort(([a], [b]) => a.localeCompare(b)),
    ),
  });
  const origin = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:5000";
  const read = unstable_cache(
    async () => {
      // The sole transport still performs no-store, credential-free API reads.
      const result = await serverApi().request(operation, options);
      if (operation === "story") {
        const body = (result as ApiResult<"story">).body;
        const id = (options as RequestOptions<"story">).path.id;
        if (
          body.data.id !== id ||
          body.data.articles.some((row) => row.story_id !== id)
        )
          throw new ApiError("contract");
      }
      if (!current(result)) throw new Uncacheable(result);
      return result;
    },
    [POLICY, origin, operation, variant],
    { tags, revalidate: operation === "articles" ? 60 : 5 },
  );
  try {
    const result = await read();
    // Never trust a framework stale return or restart its original deadline.
    return current(result)
      ? result
      : await serverApi().request(operation, options);
  } catch (error) {
    // Failed/uncertain origin responses are not persisted or fetched a second time.
    if (error instanceof Uncacheable) return error.result as ApiResult<K>;
    throw error;
  }
}
