import type { Metadata } from "next";
import { connection } from "next/server";
import { searchQuery } from "@/lib/news/search-state";
import { searchPage, SearchPage } from "@/lib/news/search";
import type { SearchParams } from "@/lib/news/route-state";
export const metadata: Metadata = {
  title: "Search news | NaijaNews",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};
export default async function Search({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  await connection();
  const { values, issue, idle } = searchQuery(await searchParams);
  const state = await searchPage(
    values.q,
    values.category,
    values.publisher,
    values.cursor,
    issue,
    idle,
  );
  return <SearchPage values={values} state={state} />;
}
