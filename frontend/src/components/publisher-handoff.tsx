import type { ReactNode } from "react";
import type { components } from "@/lib/api/schema";
import { Brand } from "./brand";
import { CategoryIcon } from "./category-icon";
import { articleCategory } from "@/lib/category-icon";
import { HandoffControls } from "./handoff-controls";

/** Inactive/collapsed until a future reviewed campaign provides content.
 * Its presence never controls continuation or the visible-delay quality cap. */
export function HandoffAdSlot({ content }: { content?: ReactNode }) {
  return content ? (
    <aside className="handoff-ad-slot" aria-label="Advertisement">
      <span>Advertisement</span>
      {content}
    </aside>
  ) : null;
}
export function PublisherHandoff({
  article,
  resolvedAt,
}: {
  article: components["schemas"]["Article"];
  resolvedAt: number;
}) {
  return (
    <section className="handoff-sheet" aria-labelledby="handoff-title">
      <Brand />
      <div className="handoff-rule" />
      <p className="eyebrow">THE STORY CONTINUES AT THE SOURCE</p>
      <CategoryIcon
        category={articleCategory(article)}
        decorative
        size="compact"
      />
      <h1 id="handoff-title" className="handoff-title">
        {article.title}
      </h1>
      <p className="handoff-publisher">
        You are heading to <strong>{article.publisher.name}</strong>.
      </p>
      <p className="handoff-destination">
        Destination: <bdi>{new URL(article.url).hostname}</bdi>
      </p>
      <HandoffAdSlot />
      <HandoffControls destination={article.url} resolvedAt={resolvedAt} />
      <p className="handoff-note">
        Independent reporting. Read the full story at its original publisher.
      </p>
    </section>
  );
}
