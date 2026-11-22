import { connection } from "next/server";
import {
  publisherPage,
  PublisherPage,
  publisherMetadata,
} from "@/lib/news/pages";
import {
  pageQuery,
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
  const query = pageQuery(await searchParams);
  return query.ok
    ? publisherMetadata(await publisherPage(slug, query.cursor))
    : unavailableMetadata("Invalid page request");
}
export default async function ResourcePage({ params, searchParams }: Props) {
  await connection();
  const { slug } = await params;
  const query = pageQuery(await searchParams);
  if (!query.ok)
    return (
      <QueryFeedback restart={`/publishers/${encodeURIComponent(slug)}`} />
    );
  return (
    <PublisherPage
      state={await publisherPage(slug, query.cursor)}
      cursor={query.cursor}
    />
  );
}
