import type { Metadata } from "next";

export type SearchParams = Record<string, string | string[] | undefined>;
export type PageQuery = { ok: true; cursor?: string } | { ok: false };
export function pageQuery(params: SearchParams): PageQuery {
  if (
    Object.entries(params).some(
      ([key, value]) => key !== "cursor" || Array.isArray(value),
    )
  )
    return { ok: false };
  const cursor = params.cursor;
  if (
    cursor !== undefined &&
    (typeof cursor !== "string" ||
      !cursor ||
      cursor.length > 4096 ||
      /[\u0000-\u0020\u007f]/.test(cursor))
  )
    return { ok: false };
  return { ok: true, cursor: cursor as string | undefined };
}
export function validSlug(slug: string): boolean {
  return (
    slug.length <= 100 && /^[a-z0-9]+(?:-[a-z0-9]+)*$(?![\s\S])/.test(slug)
  );
}
export function storyId(value: string): number | null {
  if (!/^[1-9][0-9]*$(?![\s\S])/.test(value)) return null;
  const id = Number(value);
  return Number.isSafeInteger(id) ? id : null;
}

/** Site URLs come only from deployment configuration, never the incoming Host. */
export function newsMetadata(
  title: string,
  description: string,
  path: string,
  index = true,
): Metadata {
  let canonical: string | undefined;
  const configured = process.env.SITE_URL;
  if (configured) {
    const origin = new URL(configured);
    if (
      !["http:", "https:"].includes(origin.protocol) ||
      origin.username ||
      origin.password ||
      origin.pathname !== "/" ||
      origin.search ||
      origin.hash
    )
      throw new Error("SITE_URL must be an HTTP(S) origin");
    canonical = new URL(path, origin).href;
  }
  return {
    title: `${title} | NaijaNews`,
    description,
    alternates: { canonical: index ? canonical : undefined },
    robots: { index, follow: true },
  };
}
export function unavailableMetadata(title = "News unavailable") {
  return newsMetadata(title, "Please try again shortly.", "/", false);
}

/** Feed sections own separate endpoint-bound cursors; other routes stay strict. */
export function feedQuery(
  params: SearchParams,
): { ok: true; cursor?: string; storiesCursor?: string } | { ok: false } {
  if (
    Object.keys(params).some(
      (key) => !["cursor", "stories_cursor"].includes(key),
    )
  )
    return { ok: false };
  const articles = pageQuery(
    params.cursor === undefined ? {} : { cursor: params.cursor },
  );
  const stories = pageQuery(
    params.stories_cursor === undefined
      ? {}
      : { cursor: params.stories_cursor },
  );
  return articles.ok && stories.ok
    ? { ok: true, cursor: articles.cursor, storiesCursor: stories.cursor }
    : { ok: false };
}
