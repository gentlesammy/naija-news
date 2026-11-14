import type { components } from "@/lib/api/schema";
export const publisher: components["schemas"]["Publisher"] = {
  id: 1,
  slug: "punch",
  name: "Punch",
  website_url: "https://punchng.com/",
};
export const category: components["schemas"]["Category"] = {
  id: 2,
  slug: "politics",
  name: "Politics",
};
export const tag: components["schemas"]["Tag"] = {
  id: 3,
  slug: "oyo",
  name: "Oyo",
  kind: "place",
};
export const article: components["schemas"]["Article"] = {
  id: 4,
  title: "New report from Oyo",
  summary: "A plain text summary.",
  url: "https://punchng.com/report",
  published_at: "2026-11-14T12:00:00Z",
  publisher,
  categories: [category],
  tags: [tag],
  story_id: 5,
  image: null,
};
export const story: components["schemas"]["Story"] = {
  id: 5,
  lead_article: article,
  publisher_count: 4,
  score: 3.5,
  last_updated_at: article.published_at,
  other_outlets: [],
};
export const pageMeta = { has_more: false, next_cursor: null };
