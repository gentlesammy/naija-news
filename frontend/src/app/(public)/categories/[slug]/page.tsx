import { connection } from "next/server";
import { notFound } from "next/navigation";
import { feedPage, feedMetadata, FeedPage } from "@/lib/news/pages";
import {
  feedQuery,
  validSlug,
  unavailableMetadata,
  type SearchParams,
} from "@/lib/news/route-state";
import { QueryFeedback } from "@/components/news-pages";

type Props = {
  params: Promise<{ slug: string }>;
  searchParams: Promise<SearchParams>;
};
export async function generateMetadata({ params, searchParams }: Props) {
  await connection();
  const { slug } = await params;
  if (!validSlug(slug)) return unavailableMetadata("Page not found");
  const query = feedQuery(await searchParams);
  return query.ok
    ? feedMetadata(
        await feedPage("category", slug, query.cursor, query.storiesCursor),
      )
    : unavailableMetadata("Invalid page request");
}
export default async function ResourcePage({ params, searchParams }: Props) {
  await connection();
  const { slug } = await params;
  if (!validSlug(slug)) notFound();
  const query = feedQuery(await searchParams);
  if (!query.ok)
    return (
      <QueryFeedback restart={`/categories/${encodeURIComponent(slug)}`} />
    );
  return (
    <FeedPage
      state={await feedPage(
        "category",
        slug,
        query.cursor,
        query.storiesCursor,
      )}
      cursor={query.cursor}
      storiesCursor={query.storiesCursor}
    />
  );
}
