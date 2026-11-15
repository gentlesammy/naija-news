import Link from "next/link";
import type { ApiError, ApiBody } from "@/lib/api/client";
import type { ReadResult } from "@/lib/news/reads";
import { ProgressiveList } from "./progressive-list";
import { articleScope, pageHref } from "@/lib/news/pagination";
import { CategoryNavigation } from "./public-shell";
import { EmptyState, UnavailableState } from "./news-states";
import { FeedDensity } from "./feed-density";
import { PageIntro } from "./page-intro";

export function PageNavigation({
  result,
  activePath,
}: {
  result: ReadResult<ApiBody<"categories">>;
  activePath: string;
}) {
  return result.ok ? (
    <CategoryNavigation
      categories={result.value.data}
      activePath={activePath}
    />
  ) : (
    <aside
      className="navigation-notice"
      aria-label="Category navigation unavailable"
    >
      <p>Category navigation is temporarily unavailable.</p>
    </aside>
  );
}
export function QueryFeedback({ restart }: { restart: string }) {
  return (
    <section
      aria-label="Invalid page request"
      className="news-state query-feedback"
    >
      <p className="eyebrow">Page request</p>
      <h1>Check this page request</h1>
      <p>
        Use one cursor per news section to navigate these headlines. Other
        filters are not supported here.
      </p>
      <Link prefetch={false} className="text-action" href={restart}>
        Open the first page
      </Link>
    </section>
  );
}
export function ReadFailure({
  error,
  restart,
}: {
  error: ApiError;
  restart: string;
}) {
  return error.status === 400 && error.problem?.code === "invalid_cursor" ? (
    <div className="news-state" role="status">
      <p>This page link is invalid or has expired.</p>
      <Link prefetch={false} className="text-action" href={restart}>
        Restart from the first page
      </Link>
    </div>
  ) : (
    <UnavailableState retryAfterSeconds={error.retryAfterSeconds} />
  );
}
export function PageUnavailable({
  title,
  error,
  restart,
}: {
  title: string;
  error: ApiError;
  restart: string;
}) {
  return (
    <>
      <PageIntro
        eyebrow="Please try again"
        title={title}
        description="We could not load this view of the news."
      />
      <ReadFailure error={error} restart={restart} />
    </>
  );
}
export function NextPage({
  meta,
  base,
  label,
  continuation,
}: {
  meta: ApiBody<"categories">["meta"];
  base: string;
  label: string;
  continuation?: boolean;
}) {
  return (
    <nav className="page-navigation" aria-label={label}>
      {meta.has_more && meta.next_cursor && (
        <Link
          prefetch={false}
          href={`${base}?${new URLSearchParams({ cursor: meta.next_cursor })}`}
        >
          Next page
        </Link>
      )}
      {continuation && (
        <Link prefetch={false} href={base}>
          Back to the first page
        </Link>
      )}
      {!meta.has_more && <span>End of this list</span>}
    </nav>
  );
}
export function ArticlesSection({
  result,
  base,
  now,
  cursor,
  title = "Latest headlines",
  storiesCursor,
}: {
  result: ReadResult<ApiBody<"articles">>;
  base: string;
  now: number;
  cursor?: string;
  title?: string;
  storiesCursor?: string;
}) {
  if (!result.ok)
    return (
      <section className="news-section" aria-labelledby="latest">
        <h2 id="latest">{title}</h2>
        <ReadFailure
          error={result.error}
          restart={pageHref(base, "cursor", undefined, storiesCursor)}
        />
      </section>
    );
  return (
    <ProgressiveList
      scope={articleScope(base)}
      initial={{
        kind: "articles",
        data: result.value.data,
        meta: result.value.meta,
      }}
      base={base}
      cursor={cursor}
      otherCursor={storiesCursor}
      now={now}
      id="latest"
      title={title}
      emptyTitle={cursor ? "No reports on this page" : undefined}
    />
  );
}
export function FeedSections({
  stories,
  articles,
  base,
  cursor,
  storiesCursor,
  now,
}: {
  now: number;
  storiesCursor?: string;
  stories: ReadResult<ApiBody<"stories">>;
  articles: ReadResult<ApiBody<"articles">>;
  base: string;
  cursor?: string;
}) {
  return (
    <FeedDensity>
      <div className="feed-layout">
        <div className="feed-stories">
          {stories.ok ? (
            <ProgressiveList
              scope={{
                kind: "stories",
                query: {
                  category: articleScope(base).query.category,
                  tag: articleScope(base).query.tag,
                },
              }}
              initial={{
                kind: "stories",
                data: stories.value.data,
                meta: stories.value.meta,
              }}
              base={base}
              cursor={storiesCursor}
              otherCursor={cursor}
              id="top-stories"
              title="Top stories"
              now={now}
            />
          ) : (
            <section className="news-section" aria-labelledby="top-stories">
              <div className="section-heading">
                <h2 id="top-stories">Top stories</h2>
              </div>
              <ReadFailure
                error={stories.error}
                restart={pageHref(base, "stories_cursor", undefined, cursor)}
              />
            </section>
          )}
        </div>
        <div className="feed-latest">
          <ArticlesSection
            result={articles}
            base={base}
            now={now}
            cursor={cursor}
            storiesCursor={storiesCursor}
          />
        </div>
      </div>
    </FeedDensity>
  );
}

export function EmptyCoverage() {
  return (
    <EmptyState title="No reports on this coverage page">
      Restart coverage to see the current reports.
    </EmptyState>
  );
}
