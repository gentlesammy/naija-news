import { connection } from "next/server";
import { notFound } from "next/navigation";
import { feedPage, feedMetadata, FeedPage } from "@/lib/news/pages";
import {
  pageQuery,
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
  const query = pageQuery(await searchParams);
  return query.ok
    ? feedMetadata(await feedPage("category", slug, query.cursor))
    : unavailableMetadata("Invalid page request");
}
export default async function ResourcePage({ params, searchParams }: Props) {
  await connection();
  const { slug } = await params;
  if (!validSlug(slug)) notFound();
  const query = pageQuery(await searchParams);
  if (!query.ok)
    return (
      <QueryFeedback restart={`/categories/${encodeURIComponent(slug)}`} />
    );
  return (
    <FeedPage
      state={await feedPage("category", slug, query.cursor)}
      cursor={query.cursor}
    />
  );
}
