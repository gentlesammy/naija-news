import Link from "next/link";
import type { components } from "@/lib/api/schema";
import { articleHref } from "@/lib/article-link";
import { articleCategory, storyCategory } from "@/lib/category-icon";
import { CategoryIcon } from "./category-icon";
import { PublishedTime } from "./published-time";
import { EmptyState } from "./news-states";

type Article = components["schemas"]["Article"];
type Story = components["schemas"]["Story"];
function Headline({ article, now }: { article: Article; now: number }) {
  const href = articleHref(article);
  return (
    <div className="headline-body">
      <h3 className="headline-title">
        {href ? (
          <a href={href} target="_blank" rel="noopener noreferrer">
            {article.title}
            <span className="sr-only"> (opens publisher in a new tab)</span>
            <span className="outbound-indicator" aria-hidden="true">
              &nbsp;&#8599;
            </span>
          </a>
        ) : (
          <span>{article.title}</span>
        )}
      </h3>
      <p className="headline-meta">
        <Link
          prefetch={false}
          className="publisher-label"
          href={`/publishers/${encodeURIComponent(article.publisher.slug)}`}
        >
          {article.publisher.name}
        </Link>
        <span className="meta-divider" aria-hidden="true">
          &middot;
        </span>
        <PublishedTime publishedAt={article.published_at} now={now} />
      </p>
      {article.summary && <p className="headline-summary">{article.summary}</p>}
      {article.tags.length > 0 && (
        <ul className="headline-tags" aria-label="Related topics">
          {article.tags.slice(0, 3).map((tag) => (
            <li key={tag.id}>
              <Link
                prefetch={false}
                href={`/tags/${encodeURIComponent(tag.slug)}`}
              >
                {tag.name}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
function CategoryLabel({
  category,
}: {
  category: ReturnType<typeof articleCategory>;
}) {
  return (
    <p className="category-label">
      {category ? (
        <Link
          prefetch={false}
          href={`/categories/${encodeURIComponent(category.slug)}`}
        >
          {category.name}
        </Link>
      ) : (
        "News"
      )}
    </p>
  );
}
export function HeadlineList({
  id,
  title,
  articles,
  now,
  emptyTitle,
}: {
  id: string;
  title: string;
  articles: readonly Article[];
  now: number;
  emptyTitle?: string;
}) {
  return (
    <section
      aria-labelledby={id}
      className={`news-section article-section${id === "coverage" ? " coverage-section" : ""}`}
    >
      <div className="section-heading">
        <h2 id={id}>{title}</h2>
        <span className="section-caption">
          {articles.length
            ? `${articles.length} on this page`
            : "From the source"}
        </span>
      </div>
      {articles.length ? (
        <ul className="headline-list">
          {articles.map((article) => {
            const category = articleCategory(article);
            return (
              <li key={article.id} className="headline-row">
                <CategoryIcon category={category} decorative size="compact" />
                <div className="headline-content">
                  <CategoryLabel category={category} />
                  <Headline article={article} now={now} />
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <EmptyState title={emptyTitle}>
          New reports will appear here when available.
        </EmptyState>
      )}
    </section>
  );
}
export function StoryList({
  id,
  title,
  stories,
  now,
}: {
  id: string;
  title: string;
  stories: readonly Story[];
  now: number;
}) {
  return (
    <section aria-labelledby={id} className="news-section story-section">
      <div className="section-heading">
        <h2 id={id}>{title}</h2>
        <span className="section-caption">The bigger picture</span>
      </div>
      {stories.length ? (
        <ul className="story-grid">
          {stories.map((story, index) => {
            const category = storyCategory(story);
            return (
              <li
                key={story.id}
                className={`story-card${index === 0 ? " story-card--featured" : ""}`}
              >
                <div className="story-card-top">
                  <CategoryIcon category={category} decorative />
                  <span className="story-kicker">
                    {index === 0 ? "In focus" : "Story coverage"}
                  </span>
                </div>
                <div className="headline-content">
                  <CategoryLabel category={category} />
                  <Headline article={story.lead_article} now={now} />
                </div>
                <div className="story-card-bottom">
                  <Link
                    prefetch={false}
                    className="coverage-link"
                    href={`/stories/${story.id}`}
                  >
                    <span className="coverage-dots" aria-hidden="true">
                      <i />
                      <i />
                      <i />
                    </span>
                    Compare {story.publisher_count}{" "}
                    {story.publisher_count === 1 ? "outlet" : "outlets"}
                    <span className="sr-only">
                      : {story.lead_article.title}
                    </span>
                    <span aria-hidden="true">&nbsp;&rarr;</span>
                  </Link>
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <EmptyState title="No top stories yet">
          Coverage will appear here when available.
        </EmptyState>
      )}
    </section>
  );
}
