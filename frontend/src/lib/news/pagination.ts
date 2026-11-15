import {
  ApiError,
  createApiClient,
  type ApiBody,
  type RequestOptions,
} from "@/lib/api/client";
import { searchHref } from "./search-state";

type Queries = {
  articles: NonNullable<RequestOptions<"articles">["query"]>;
  stories: NonNullable<RequestOptions<"stories">["query"]>;
  search: NonNullable<RequestOptions<"search">["query"]>;
};
type Query<K extends keyof Queries> = Queries[K];
export type ListScope =
  | {
      kind: "articles";
      query: Pick<Query<"articles">, "category" | "tag" | "publisher">;
    }
  | { kind: "stories"; query: Pick<Query<"stories">, "category" | "tag"> }
  | { kind: "coverage"; id: NonNullable<RequestOptions<"story">["path"]>["id"] }
  | {
      kind: "search";
      query: Pick<Query<"search">, "q" | "category" | "publisher">;
    };
export type ListPage =
  | {
      kind: "articles";
      data: ApiBody<"search">["data"];
      meta: ApiBody<"search">["meta"];
    }
  | {
      kind: "stories";
      data: ApiBody<"stories">["data"];
      meta: ApiBody<"stories">["meta"];
    };
export const MAX_RETAINED_PAGES = 5;
export const MAX_RETAINED_ARTICLES = 100;
export const MAX_RETAINED_STORIES = 50;

export function articleScope(
  base: string,
): Extract<ListScope, { kind: "articles" }> {
  const match = /^\/(categories|tags|publishers)\/([a-z0-9-]+)$/.exec(base);
  return {
    kind: "articles",
    query: match
      ? {
          [match[1] === "categories"
            ? "category"
            : match[1] === "tags"
              ? "tag"
              : "publisher"]: match[2],
        }
      : {},
  };
}
export function pageHref(
  base: string,
  parameter: "cursor" | "stories_cursor",
  cursor?: string,
  otherCursor?: string,
): string {
  const query = new URLSearchParams();
  if (otherCursor)
    query.set(
      parameter === "cursor" ? "stories_cursor" : "cursor",
      otherCursor,
    );
  if (cursor) query.set(parameter, cursor);
  return base + (query.size ? "?" + query : "");
}
export function listHref(
  scope: ListScope,
  base: string,
  cursor?: string,
  otherCursor?: string,
) {
  return scope.kind === "search"
    ? searchHref(scope.query, cursor)
    : pageHref(
        base,
        scope.kind === "stories" ? "stories_cursor" : "cursor",
        cursor,
        otherCursor,
      );
}
export function uniqueRows<T extends { id: number }>(
  current: readonly T[],
  next: readonly T[],
): T[] {
  const seen = new Set(current.map((item) => item.id));
  return [
    ...current,
    ...next.filter((item) => {
      if (seen.has(item.id)) return false;
      seen.add(item.id);
      return true;
    }),
  ];
}
export function appendPage(current: ListPage, next: ListPage): ListPage {
  if (current.kind === "articles" && next.kind === "articles")
    return {
      kind: "articles",
      data: uniqueRows(current.data, next.data),
      meta: next.meta,
    };
  if (current.kind === "stories" && next.kind === "stories")
    return {
      kind: "stories",
      data: uniqueRows(current.data, next.data),
      meta: next.meta,
    };
  throw new ApiError("contract");
}
export async function fetchListPage(
  scope: ListScope,
  cursor: string,
  signal: AbortSignal,
): Promise<ListPage> {
  const api = createApiClient();
  switch (scope.kind) {
    case "articles": {
      const result = await api.request("articles", {
        query: { ...scope.query, cursor, limit: 20 },
        signal,
      });
      return {
        kind: "articles",
        data: result.body.data,
        meta: result.body.meta,
      };
    }
    case "stories": {
      const result = await api.request("stories", {
        query: { ...scope.query, cursor, limit: 10 },
        signal,
      });
      return {
        kind: "stories",
        data: result.body.data,
        meta: result.body.meta,
      };
    }
    case "search": {
      const result = await api.request("search", {
        query: { ...scope.query, cursor, limit: 20 },
        signal,
      });
      return {
        kind: "articles",
        data: result.body.data,
        meta: result.body.meta,
      };
    }
    case "coverage": {
      const result = await api.request("story", {
        path: { id: scope.id },
        query: { cursor, limit: 20 },
        signal,
      });
      if (
        result.body.data.id !== scope.id ||
        result.body.data.articles.some((item) => item.story_id !== scope.id)
      )
        throw new ApiError("contract");
      return {
        kind: "articles",
        data: result.body.data.articles,
        meta: result.body.meta,
      };
    }
  }
}
