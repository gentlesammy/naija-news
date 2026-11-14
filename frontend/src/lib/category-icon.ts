import type { components } from "@/lib/api/schema";

type Category = components["schemas"]["Category"];
type Article = components["schemas"]["Article"];
type Story = components["schemas"]["Story"];

const segmenter = new Intl.Segmenter("und", { granularity: "grapheme" });

/** Shared web/mobile contract: uppercase, then take two letter graphemes. */
export function categoryLetters(name?: string | null): string {
  const letters = Array.from(
    segmenter.segment((name ?? "").normalize("NFC").toUpperCase()),
    ({ segment }) => segment,
  ).filter((segment) => /^\p{L}/u.test(segment));
  return letters.length >= 2 ? letters.slice(0, 2).join("") : "NN";
}

export function articleCategory(
  article: Pick<Article, "categories">,
): Category | null {
  return article.categories[0] ?? null;
}

/** v1 stories expose the public lead, not the internal primary category. */
export function storyCategory(
  story: Pick<Story, "lead_article">,
): Category | null {
  return articleCategory(story.lead_article);
}

export const CATEGORY_ICON_COLORS = [
  "#1e40af",
  "#166534",
  "#6b21a8",
  "#9a3412",
] as const;
export const CATEGORY_ICON_NEUTRAL = "#374151";

export function categoryColor(slug?: string | null): string {
  if (!slug) return CATEGORY_ICON_NEUTRAL;
  // Stable scalar-value hash; independent of locale and category display name.
  let hash = 0;
  for (const character of slug) {
    hash = (hash * 31 + character.codePointAt(0)!) >>> 0;
  }
  return CATEGORY_ICON_COLORS[hash % CATEGORY_ICON_COLORS.length];
}
