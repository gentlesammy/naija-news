import "server-only";
import { cache } from "react";
import Link from "next/link";
import type { ApiBody } from "@/lib/api/client";
import { serverApi } from "@/lib/api/server";
import { attempt, readNavigation } from "./reads";
import { searchHref, type SearchValues } from "./search-state";
import { SearchForm } from "@/components/search-form";
import { PageIntro } from "@/components/page-intro";
import { PageNavigation } from "@/components/news-pages";
import { ProgressiveList } from "@/components/progressive-list";
import { FeedDensity } from "@/components/feed-density";
import { UnavailableState } from "@/components/news-states";

export const searchPage = cache(
  async (
    q: string,
    category?: string,
    publisher?: string,
    cursor?: string,
    issue?: string,
    idle = false,
  ) => {
    const [navigation, results] = await Promise.all([
      readNavigation(),
      issue || idle
        ? Promise.resolve(null)
        : attempt(
            async () =>
              (
                await serverApi().request("search", {
                  query: { q, category, publisher, cursor, limit: 20 },
                })
              ).body,
          ),
    ]);
    return { navigation, results, now: Date.now(), issue, idle };
  },
);
export function SearchPagination({
  meta,
  values,
}: {
  meta: ApiBody<"search">["meta"];
  values: SearchValues;
}) {
  return (
    <nav className="page-navigation" aria-label="Search result pages">
      {meta.has_more && meta.next_cursor && (
        <Link prefetch={false} href={searchHref(values, meta.next_cursor)}>
          Next page
        </Link>
      )}
      {values.cursor && (
        <Link prefetch={false} href={searchHref(values)}>
          Back to the first page
        </Link>
      )}
      {!meta.has_more && <span>End of this list</span>}
    </nav>
  );
}
export function SearchPage({
  values,
  state,
}: {
  values: SearchValues;
  state: Awaited<ReturnType<typeof searchPage>>;
}) {
  const error =
    state.results && !state.results.ok ? state.results.error : undefined;
  const retry =
    error && [429, 503].includes(error.status ?? 0)
      ? (error.retryAfterSeconds ?? (error.status === 429 ? 60 : 5))
      : undefined;
  return (
    <>
      <PageNavigation result={state.navigation} activePath="/search" />
      <PageIntro
        eyebrow="NEWS SEARCH"
        title="Search Nigerian news"
        description="Find reporting from approved publishers. Results follow the API's relevance and recency ranking."
      />
      <SearchForm
        key={searchHref(values, values.cursor)}
        values={values}
        categories={state.navigation.ok ? state.navigation.value.data : []}
        retryAfterSeconds={retry}
      />
      {state.issue ? (
        <section className="news-state" role="status">
          <h2>Check this search request</h2>
          <p>{state.issue}</p>
          <Link prefetch={false} href="/search">
            Start a new search
          </Link>
        </section>
      ) : state.idle ? (
        <p className="search-guidance">
          Enter a query to search headlines. Choose a category or publisher to
          narrow the results.
        </p>
      ) : error ? (
        <section className="news-state" aria-label="Search unavailable">
          {error.problem?.code === "invalid_cursor" ? (
            <>
              <h2>This result-page link has expired or is invalid</h2>
              <p>Restart without the old cursor to see current results.</p>
              <Link prefetch={false} href={searchHref(values)}>
                Restart this search
              </Link>
            </>
          ) : error.status === 400 ? (
            <>
              <h2>Check your search terms</h2>
              <p>
                Use a query with searchable words. Quotes and -word exclusions
                are supported.
              </p>
            </>
          ) : error.status === 404 ? (
            <>
              <h2>A search filter is unavailable</h2>
              <p>
                Choose an existing category and active publisher, then search
                again.
              </p>
            </>
          ) : error.status === 422 ? (
            <>
              <h2>Check your search filters</h2>
              <p>Use valid category and publisher short names.</p>
            </>
          ) : (
            <>
              <h2>Search is temporarily unavailable</h2>
              <UnavailableState retryAfterSeconds={retry} />
            </>
          )}
        </section>
      ) : (
        state.results?.ok && (
          <FeedDensity>
            <p className="search-terms">
              Results for <strong>{values.q}</strong>
            </p>
            <ProgressiveList
              scope={{
                kind: "search",
                query: {
                  q: values.q,
                  category: values.category,
                  publisher: values.publisher,
                },
              }}
              initial={{
                kind: "articles",
                data: state.results.value.data,
                meta: state.results.value.meta,
              }}
              base="/search"
              cursor={values.cursor}
              now={state.now}
              id="search-results"
              title="Search results"
              emptyTitle="No matching headlines"
              navigationLabel="Search result pages"
            />
          </FeedDensity>
        )
      )}
    </>
  );
}
