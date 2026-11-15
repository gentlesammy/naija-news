import "server-only";
import { cache } from "react";
import { notFound } from "next/navigation";
import Link from "next/link";
import { ApiError } from "@/lib/api/client";
import {
  isMissing,
  readCategory,
  readTag,
  readFeed,
  readPublisher,
  readArticles,
  readNavigation,
  readStory,
} from "./reads";
import {
  newsMetadata,
  unavailableMetadata,
  validSlug,
  storyId,
} from "./route-state";
import {
  FeedSections,
  PageNavigation,
  PageUnavailable,
  ArticlesSection,
} from "@/components/news-pages";
import { ProgressiveList } from "@/components/progressive-list";
import { CategoryIcon } from "@/components/category-icon";
import { storyCategory } from "@/lib/category-icon";
import { PublishedTime } from "@/components/published-time";
import { articleHref } from "@/lib/article-link";
import { FeedDensity } from "@/components/feed-density";
import { PageIntro } from "@/components/page-intro";
import { NewHeadlines } from "@/components/new-headlines";

type FeedKind = "home" | "category" | "tag";
export const feedPage = cache(
  async (
    kind: FeedKind,
    slug: string,
    cursor?: string,
    storiesCursor?: string,
  ) => {
    const base =
      kind === "home"
        ? "/"
        : `/${kind === "category" ? "categories" : "tags"}/${encodeURIComponent(slug)}`;
    let title = "Nigerian news";
    if (kind !== "home") {
      if (!validSlug(slug)) return { kind: "missing", base } as const;
      const result = await (kind === "category"
        ? readCategory(slug)
        : readTag(slug));
      if (!result.ok)
        return {
          kind: "unavailable",
          title: "News unavailable",
          error: result.error,
          base,
        } as const;
      if (!result.value) return { kind: "missing", base } as const;
      title = `${result.value.name} news`;
    }
    const feed = await readFeed(
      kind === "category" ? slug : undefined,
      kind === "tag" ? slug : undefined,
      cursor,
      storiesCursor,
    );
    return { kind: "ready", title, base, feed, now: Date.now() } as const;
  },
);
type FeedState = Awaited<ReturnType<typeof feedPage>>;
export function feedMetadata(state: FeedState) {
  if (state.kind === "missing") return unavailableMetadata("Page not found");
  if (state.kind === "unavailable") return unavailableMetadata();
  if (!state.feed.articles.ok && !state.feed.stories.ok)
    return unavailableMetadata();
  return newsMetadata(
    state.title,
    `Top stories and latest headlines: ${state.title}. Read the reports at their original publishers.`,
    state.base,
    state.feed.articles.ok && state.feed.stories.ok,
  );
}
export function FeedPage({
  state,
  cursor,
  storiesCursor,
}: {
  state: FeedState;
  cursor?: string;
  storiesCursor?: string;
}) {
  if (state.kind === "missing") notFound();
  if (state.kind === "unavailable")
    return (
      <PageUnavailable
        title={state.title}
        error={state.error}
        restart={state.base}
      />
    );
  return (
    <>
      <PageNavigation result={state.feed.navigation} activePath={state.base} />
      <PageIntro
        eyebrow={
          state.base === "/"
            ? "THE NIGERIAN NEWS BRIEFING"
            : "YOUR TOPIC BRIEFING"
        }
        title={state.title}
        description="Top stories and the latest headlines from approved publishers."
      />
      {state.feed.articles.ok && (
        <NewHeadlines
          baseline={state.feed.articles.value.meta.updates_version}
          base={state.base}
        />
      )}
      <FeedSections
        stories={state.feed.stories}
        articles={state.feed.articles}
        base={state.base}
        cursor={cursor}
        storiesCursor={storiesCursor}
        now={state.now}
      />
    </>
  );
}

export const publisherPage = cache(async (slug: string, cursor?: string) => {
  const base = `/publishers/${encodeURIComponent(slug)}`;
  if (!validSlug(slug)) return { kind: "missing", base } as const;
  const resource = await readPublisher(slug);
  if (!resource.ok)
    return { kind: "unavailable", error: resource.error, base } as const;
  if (!resource.value) return { kind: "missing", base } as const;
  const [articles, navigation] = await Promise.all([
    readArticles(undefined, undefined, slug, cursor),
    readNavigation(),
  ]);
  return {
    kind: "ready",
    publisher: resource.value,
    now: Date.now(),
    articles,
    navigation,
    base,
  } as const;
});
type PublisherState = Awaited<ReturnType<typeof publisherPage>>;
export function publisherMetadata(state: PublisherState) {
  if (state.kind === "missing") return unavailableMetadata("Page not found");
  if (state.kind === "unavailable") return unavailableMetadata();
  if (!state.articles.ok)
    return unavailableMetadata("Publisher headlines unavailable");
  return newsMetadata(
    `${state.publisher.name} news`,
    `Latest headlines from ${state.publisher.name}, linking to the original reports.`,
    state.base,
    state.articles.ok,
  );
}
export function PublisherPage({
  state,
  cursor,
}: {
  state: PublisherState;
  cursor?: string;
}) {
  if (state.kind === "missing") notFound();
  if (state.kind === "unavailable")
    return (
      <PageUnavailable
        title="Publisher unavailable"
        error={state.error}
        restart={state.base}
      />
    );
  const now = state.now;
  return (
    <>
      <PageNavigation result={state.navigation} activePath={state.base} />
      <PageIntro
        eyebrow="FROM THE PUBLISHER"
        title={`${state.publisher.name} news`}
        description={`Explore the latest reporting from ${state.publisher.name}.`}
      >
        <a
          className="coverage-link"
          href={state.publisher.website_url}
          target="_blank"
          rel="noopener noreferrer"
        >
          Visit {state.publisher.name}
          <span className="sr-only"> (opens publisher in a new tab)</span>
        </a>
      </PageIntro>
      <FeedDensity>
        <div className="publisher-feed">
          <ArticlesSection
            result={state.articles}
            base={state.base}
            now={now}
            cursor={cursor}
          />
        </div>
      </FeedDensity>
    </>
  );
}

export const storyPage = cache(async (rawId: string, cursor?: string) => {
  const base = `/stories/${encodeURIComponent(rawId)}`;
  if (!/^[1-9][0-9]*$(?![\s\S])/.test(rawId))
    return { kind: "missing", base } as const;
  const id = storyId(rawId);
  if (id === null)
    return {
      kind: "unavailable",
      base,
      error: new ApiError("contract"),
    } as const;
  const result = await readStory(id, cursor);
  if (!result.ok) {
    if (isMissing(result.error)) return { kind: "missing", base } as const;
    return { kind: "unavailable", base, error: result.error } as const;
  }
  const navigation = await readNavigation();
  return {
    kind: "ready",
    story: result.value,
    navigation,
    base,
    now: Date.now(),
  } as const;
});
type StoryState = Awaited<ReturnType<typeof storyPage>>;
export function storyMetadata(state: StoryState) {
  if (state.kind === "missing") return unavailableMetadata("Page not found");
  if (state.kind === "unavailable")
    return unavailableMetadata("Story coverage unavailable");
  return newsMetadata(
    state.story.data.lead_article.title,
    `Compare reporting from ${state.story.data.publisher_count} outlets on this story.`,
    state.base,
  );
}
export function StoryPage({
  state,
  cursor,
}: {
  state: StoryState;
  cursor?: string;
}) {
  if (state.kind === "missing") notFound();
  if (state.kind === "unavailable")
    return (
      <PageUnavailable
        title="Story coverage unavailable"
        error={state.error}
        restart={state.base}
      />
    );
  const now = state.now;
  const story = state.story.data;
  return (
    <>
      <PageNavigation result={state.navigation} activePath={state.base} />
      <header className="story-intro">
        <div className="story-intro-label">
          <CategoryIcon category={storyCategory(story)} />
          <span className="eyebrow">ONE STORY. EVERY ANGLE.</span>
        </div>
        <h1 className="page-title">
          <a
            href={articleHref(story.lead_article) ?? undefined}
            target="_blank"
            rel="noopener noreferrer"
          >
            {story.lead_article.title}
            <span className="sr-only"> (opens publisher in a new tab)</span>
          </a>
        </h1>
        <p className="story-outlet-count">
          {story.publisher_count}{" "}
          {story.publisher_count === 1
            ? "outlet reporting"
            : "outlets reporting"}
        </p>
        <p>
          Updated{" "}
          <PublishedTime publishedAt={story.last_updated_at} now={now} />
        </p>
        <Link
          prefetch={false}
          href={`/publishers/${encodeURIComponent(story.lead_article.publisher.slug)}`}
        >
          Lead publisher: {story.lead_article.publisher.name}
        </Link>
      </header>
      <FeedDensity>
        <ProgressiveList
          scope={{ kind: "coverage", id: story.id }}
          initial={{
            kind: "articles",
            data: story.articles,
            meta: state.story.meta,
          }}
          base={state.base}
          cursor={cursor}
          id="coverage"
          title="Coverage from publishers"
          emptyTitle="No reports on this coverage page"
          navigationLabel="Story coverage pages"
          now={now}
        />
      </FeedDensity>
    </>
  );
}
