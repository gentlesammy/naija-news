import Link from "next/link";
import type { components } from "@/lib/api/schema";
import { isHttpUrl } from "@/lib/api/contract";
import { articleCategory, storyCategory } from "@/lib/category-icon";
import { CategoryIcon } from "./category-icon";
import { PublishedTime } from "./published-time";
import { EmptyState } from "./news-states";

type Article = components["schemas"]["Article"];
type Story = components["schemas"]["Story"];
function Headline({ article, now }: { article: Article; now: number }) {
  return (
    <div className="headline-body">
      <h3 className="headline-title">
        {isHttpUrl(article.url) ? (
          <a href={article.url} target="_blank" rel="noopener noreferrer">
            {article.title}
            <span className="sr-only"> (opens publisher in a new tab)</span>
          </a>
        ) : (
          <span>{article.title}</span>
        )}
      </h3>
      <p className="headline-meta">
        <span>{article.publisher.name}</span>
        <span aria-hidden="true"> / </span>
        <PublishedTime publishedAt={article.published_at} now={now} />
      </p>
      {article.summary && <p className="headline-summary">{article.summary}</p>}
    </div>
  );
}
export function HeadlineList({
  id,
  title,
  articles,
  now,
}: {
  id: string;
  title: string;
  articles: readonly Article[];
  now: number;
}) {
  return (
    <section aria-labelledby={id} className="news-section">
      <h2 id={id}>{title}</h2>
      {articles.length ? (
        <ul className="headline-list">
          {articles.map((article) => {
            const category = articleCategory(article);
            return (
              <li key={article.id} className="headline-row">
                <CategoryIcon category={category} decorative />
                <div className="headline-content">
                  <p className="category-label">{category?.name ?? "News"}</p>
                  <Headline article={article} now={now} />
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <EmptyState>New reports will appear here when available.</EmptyState>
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
    <section aria-labelledby={id} className="news-section">
      <h2 id={id}>{title}</h2>
      {stories.length ? (
        <ul className="headline-list">
          {stories.map((story) => {
            const category = storyCategory(story);
            return (
              <li key={story.id} className="headline-row">
                <CategoryIcon category={category} decorative />
                <div className="headline-content">
                  <p className="category-label">{category?.name ?? "News"}</p>
                  <Headline article={story.lead_article} now={now} />
                  <Link
                    prefetch={false}
                    className="coverage-link"
                    href={`/stories/${story.id}`}
                  >
                    Compare {story.publisher_count}{" "}
                    {story.publisher_count === 1 ? "outlet" : "outlets"}
                    <span className="sr-only">
                      : {story.lead_article.title}
                    </span>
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
