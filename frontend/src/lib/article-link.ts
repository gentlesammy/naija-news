import type { components } from "@/lib/api/schema";
import { isHttpUrl } from "@/lib/api/contract";

/** The web journey is ID based; API article.url remains the publisher destination. */
export function articleHref(
  article: Pick<components["schemas"]["Article"], "id" | "url">,
): string | null {
  return Number.isSafeInteger(article.id) &&
    article.id > 0 &&
    isHttpUrl(article.url)
    ? `/out/${article.id}`
    : null;
}
