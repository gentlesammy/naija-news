import type { Metadata } from "next";
import { connection } from "next/server";
import { HandoffPage } from "@/lib/news/handoff";
import type { SearchParams } from "@/lib/news/route-state";

export const metadata: Metadata = {
  title: "Continue to publisher | NaijaNews",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};
export default async function OutPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<SearchParams>;
}) {
  await connection();
  const { id } = await params;
  return HandoffPage({ rawId: id, query: await searchParams });
}
