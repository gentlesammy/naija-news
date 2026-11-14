import { connection } from "next/server";
import { storyPage, StoryPage, storyMetadata } from "@/lib/news/pages";
import {
  pageQuery,
  unavailableMetadata,
  type SearchParams,
} from "@/lib/news/route-state";
import { QueryFeedback } from "@/components/news-pages";

type Props = {
  params: Promise<{ id: string }>;
  searchParams: Promise<SearchParams>;
};
export async function generateMetadata({ params, searchParams }: Props) {
  await connection();
  const { id } = await params;
  const query = pageQuery(await searchParams);
  return query.ok
    ? storyMetadata(await storyPage(id, query.cursor))
    : unavailableMetadata("Invalid page request");
}
export default async function ResourcePage({ params, searchParams }: Props) {
  await connection();
  const { id } = await params;
  const query = pageQuery(await searchParams);
  if (!query.ok)
    return <QueryFeedback restart={`/stories/${encodeURIComponent(id)}`} />;
  return (
    <StoryPage
      state={await storyPage(id, query.cursor)}
      cursor={query.cursor}
    />
  );
}
