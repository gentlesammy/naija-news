import "server-only";
import { cache } from "react";
import { notFound } from "next/navigation";
import { readArticle, isMissing } from "./reads";
import { storyId, type SearchParams } from "./route-state";
import { PublisherHandoff } from "@/components/publisher-handoff";
import Link from "next/link";
import { PageUnavailable } from "@/components/news-pages";

const resolveHandoffArticle = cache(async (id: number) => ({
  result: await readArticle(id),
  resolvedAt: Date.now(),
}));

export async function HandoffPage({
  rawId,
  query,
}: {
  rawId: string;
  query: SearchParams;
}) {
  const id = storyId(rawId);
  // No query parameters are supported, including url/next/returnTo. Invalid
  // requests never reach the API or become destination-bearing responses.
  if (id === null || Object.keys(query).length > 0)
    return (
      <section
        className="news-state query-feedback"
        aria-label="Invalid handoff request"
      >
        <h1>Check this page request</h1>
        <p>
          Open this report from a NaijaNews headline. Handoff links use a valid
          article ID and do not accept destination parameters.
        </p>
        <Link href="/" prefetch={false}>
          Return to headlines
        </Link>
      </section>
    );
  const { result, resolvedAt } = await resolveHandoffArticle(id);
  if (!result.ok) {
    if (isMissing(result.error)) notFound();
    return (
      <PageUnavailable
        title="Publisher handoff unavailable"
        error={result.error}
        restart={`/out/${id}`}
      />
    );
  }
  return (
    <PublisherHandoff article={result.value.data} resolvedAt={resolvedAt} />
  );
}
