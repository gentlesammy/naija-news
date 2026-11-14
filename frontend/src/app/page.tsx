import { connection } from "next/server";
import { feedPage, feedMetadata, FeedPage } from "@/lib/news/pages";
import {
  pageQuery,
  unavailableMetadata,
  type SearchParams,
} from "@/lib/news/route-state";
import { QueryFeedback } from "@/components/news-pages";

type Props = { searchParams: Promise<SearchParams> };
export async function generateMetadata({ searchParams }: Props) {
  await connection();
  const query = pageQuery(await searchParams);
  return query.ok
    ? feedMetadata(await feedPage("home", "", query.cursor))
    : unavailableMetadata("Invalid page request");
}
export default async function Home({ searchParams }: Props) {
  await connection();
  const query = pageQuery(await searchParams);
  if (!query.ok) return <QueryFeedback restart="/" />;
  return (
    <FeedPage
      state={await feedPage("home", "", query.cursor)}
      cursor={query.cursor}
    />
  );
}
