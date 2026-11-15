import "server-only";
import { cache } from "react";
import { ApiError, type ApiBody } from "@/lib/api/client";
import { serverApi } from "@/lib/api/server";
import { cachedNews } from "@/lib/api/news-cache";

export type ReadResult<T> =
  | { ok: true; value: T }
  | { ok: false; error: ApiError };
export async function attempt<T>(
  read: () => Promise<T>,
): Promise<ReadResult<T>> {
  try {
    return { ok: true, value: await read() };
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    return { ok: false, error };
  }
}
export function isMissing(error: ApiError) {
  return (
    error.kind === "problem" &&
    error.status === 404 &&
    error.problem?.code === "not_found"
  );
}

// React cache is request-scoped: metadata and page share reads, including failures.
// Primitive arguments keep identity stable; news envelopes also enforce origin deadlines.
export const readCategories = cache(
  async (cursor?: string) =>
    (await serverApi().request("categories", { query: { limit: 100, cursor } }))
      .body,
);
export const readNavigation = cache(() =>
  attempt(() => readCategories(undefined)),
);
export const readCategory = cache((slug: string) =>
  attempt(async () => {
    const seen = new Set<string>();
    let cursor: string | undefined;
    for (let page = 0; page < 10; page++) {
      const result = await readCategories(cursor);
      const match = result.data.find((item) => item.slug === slug);
      if (match) return match;
      if (!result.meta.has_more) return null;
      const next = result.meta.next_cursor;
      if (!next || seen.has(next)) throw new ApiError("contract");
      seen.add(next);
      cursor = next;
    }
    // Reaching the bound is not proof that a category does not exist.
    throw new ApiError("contract");
  }),
);
export const readTag = cache((slug: string) =>
  attempt(async () => {
    try {
      const body = (await serverApi().request("tag", { path: { slug } })).body;
      if (body.data.slug !== slug) throw new ApiError("contract");
      return body.data;
    } catch (error) {
      if (error instanceof ApiError && isMissing(error)) return null;
      throw error;
    }
  }),
);
export const readPublisher = cache((slug: string) =>
  attempt(async () => {
    try {
      const body = (await serverApi().request("publisher", { path: { slug } }))
        .body;
      if (body.data.slug !== slug) throw new ApiError("contract");
      return body.data;
    } catch (error) {
      if (error instanceof ApiError && isMissing(error)) return null;
      throw error;
    }
  }),
);
export const readArticles = cache(
  (category?: string, tag?: string, publisher?: string, cursor?: string) =>
    attempt(
      async () =>
        (
          await cachedNews("articles", {
            query: { limit: 20, category, tag, publisher, cursor },
          })
        ).body,
    ),
);
export const readStories = cache(
  (category?: string, tag?: string, cursor?: string) =>
    attempt(
      async () =>
        (
          await cachedNews("stories", {
            query: { limit: 10, category, tag, cursor },
          })
        ).body,
    ),
);
export const readFeed = cache(
  async (
    category?: string,
    tag?: string,
    cursor?: string,
    storiesCursor?: string,
  ) => {
    const [stories, articles, navigation] = await Promise.all([
      readStories(category, tag, storiesCursor),
      readArticles(category, tag, undefined, cursor),
      readNavigation(),
    ]);
    return { stories, articles, navigation };
  },
);
export const readStory = cache((id: number, cursor?: string) =>
  attempt(async (): Promise<ApiBody<"story">> => {
    const body = (
      await cachedNews("story", {
        path: { id },
        query: { limit: 20, cursor },
      })
    ).body;
    if (
      body.data.id !== id ||
      body.data.articles.some((article) => article.story_id !== id)
    )
      throw new ApiError("contract");
    return body;
  }),
);

export const readArticle = cache((id: number) =>
  attempt(async (): Promise<ApiBody<"article">> => {
    const body = (await serverApi().request("article", { path: { id } })).body;
    if (body.data.id !== id) throw new ApiError("contract");
    return body;
  }),
);
